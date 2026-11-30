"""Track only GDO-owned audio jobs; never touch unrelated desktop streams."""
import asyncio


class PlaybackTasks:
    tasks = set()
    speech_tasks = set()

    @classmethod
    def start(cls, coroutine, *, speech=False):
        task = asyncio.create_task(coroutine)
        cls.tasks.add(task)
        task.add_done_callback(cls.tasks.discard)
        if speech:
            cls.speech_tasks.add(task)
            task.add_done_callback(cls.speech_tasks.discard)
        return task

    @classmethod
    async def stop(cls, *, speech_only=False):
        current = asyncio.current_task()
        tasks = cls.speech_tasks if speech_only else cls.tasks
        active = [task for task in tuple(tasks) if task is not current and not task.done()]
        for task in active:
            if not task.cancelling():
                task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        return len(active)
