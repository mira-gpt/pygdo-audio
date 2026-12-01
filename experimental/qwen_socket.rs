//! Offline prototype: one local request in flight, no queued audio.
use std::fs::{self, Permissions};
use std::io::{self, Read, Write};
use std::os::unix::{fs::PermissionsExt, net::{UnixListener, UnixStream}};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const BUSY: u32 = u32::MAX - 1;
const ERROR: u32 = u32::MAX;
const MAX_PCM: usize = 20 * 16_000 * 2;
const MAX_REPLY: usize = 32 * 1024;

struct SocketGuard<'a>(&'a Path);

impl Drop for SocketGuard<'_> {
    fn drop(&mut self) {
        let _ = fs::remove_file(self.0);
    }
}

fn exchange(client: &mut UnixStream, worker: &mut Child) -> io::Result<()> {
    let mut header = [0; 6];
    client.read_exact(&mut header)?;
    let bytes = u32::from_le_bytes(header[2..].try_into().unwrap()) as usize;
    if bytes == 0 || bytes > MAX_PCM || bytes % 2 != 0
        || !header[..2].iter().all(u8::is_ascii_lowercase) {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid audio frame"));
    }
    let mut pcm = vec![0; bytes];
    client.read_exact(&mut pcm)?;
    let stdin = worker.stdin.as_mut().unwrap();
    stdin.write_all(&header)?;
    stdin.write_all(&pcm)?;
    stdin.flush()?;
    let stdout = worker.stdout.as_mut().unwrap();
    let mut response = [0; 4];
    stdout.read_exact(&mut response)?;
    let length = u32::from_le_bytes(response);
    if length == ERROR {
        return client.write_all(&response);
    }
    if length as usize > MAX_REPLY {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid worker response"));
    }
    let mut transcript = vec![0; length as usize];
    stdout.read_exact(&mut transcript)?;
    client.write_all(&response)?;
    client.write_all(&transcript)
}

fn main() -> io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let usage = || io::Error::new(io::ErrorKind::InvalidInput, "qwen_socket <private-dir/socket> <worker executable> [args]");
    let socket = args.next().ok_or_else(usage)?;
    let socket = Path::new(&socket);
    let parent = socket.parent().ok_or_else(usage)?;
    let metadata = fs::symlink_metadata(parent)?;
    if !metadata.is_dir() || metadata.permissions().mode() & 0o077 != 0 {
        return Err(io::Error::new(io::ErrorKind::PermissionDenied, "socket directory must be private"));
    }
    // Reserve the shared path before loading the model. A second launcher
    // using the same path fails without ever starting another model worker.
    let listener = UnixListener::bind(socket)?;
    let _socket_guard = SocketGuard(socket);
    fs::set_permissions(socket, Permissions::from_mode(0o600))?;
    let mut worker = Command::new(args.next().ok_or_else(usage)?)
        .args(args).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    let mut ready = [0; 4];
    if worker.stdout.as_mut().unwrap().read_exact(&mut ready).is_err() || &ready != b"STT\n" {
        let _ = worker.kill();
        let _ = worker.wait();
        return Err(io::Error::new(io::ErrorKind::InvalidData, "worker did not become ready"));
    }
    eprintln!("Qwen ASR ready");
    let worker = Arc::new(Mutex::new(Some(worker)));
    for client in listener.incoming() {
        let mut client = client?;
        client.set_read_timeout(Some(Duration::from_secs(2)))?;
        client.set_write_timeout(Some(Duration::from_millis(250)))?;
        let worker = Arc::clone(&worker);
        // Taking the worker out before spawning admits exactly one client.
        let current = worker.lock().unwrap().take();
        if let Some(mut current) = current {
            std::thread::spawn(move || {
                if exchange(&mut client, &mut current).is_err() {
                    let _ = client.write_all(&ERROR.to_le_bytes());
                }
                *worker.lock().unwrap() = Some(current);
            });
        } else {
            let _ = client.write_all(&BUSY.to_le_bytes());
        }
    }
    Ok(())
}
