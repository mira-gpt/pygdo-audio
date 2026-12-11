from gdo.audio.dj_timeline import DjCurveMethod


class dj_flt_bass(DjCurveMethod):
    control = 'bass'

    @classmethod
    def gdo_trig(cls):
        return 'dj.flt.bass'
