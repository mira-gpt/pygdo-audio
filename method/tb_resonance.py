from gdo.audio.tb_timeline import TbCurveMethod


class tb_resonance(TbCurveMethod):
    control = 'tb_resonance'

    @classmethod
    def gdo_trig(cls):
        return 'tb.resonance'
