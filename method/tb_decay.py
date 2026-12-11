from gdo.audio.tb_timeline import TbCurveMethod


class tb_decay(TbCurveMethod):
    control = 'tb_decay'

    @classmethod
    def gdo_trig(cls):
        return 'tb.decay'
