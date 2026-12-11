from gdo.audio.dj_timeline import DjCurveMethod


class dj_volume(DjCurveMethod):
    control = 'volume'

    @classmethod
    def gdo_trig(cls):
        return 'dj.volume'
