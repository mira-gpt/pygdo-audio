from gdo.audio.dj_timeline import DjCurveMethod


class dj_flt_treble(DjCurveMethod):
    control = 'treble'

    @classmethod
    def gdo_trig(cls):
        return 'dj.flt.treble'
