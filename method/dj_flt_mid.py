from gdo.audio.dj_timeline import DjCurveMethod


class dj_flt_mid(DjCurveMethod):
    control = 'mid'

    @classmethod
    def gdo_trig(cls):
        return 'dj.flt.mid'
