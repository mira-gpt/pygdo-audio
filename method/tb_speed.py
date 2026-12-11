from gdo.audio.tb_timeline import TbCurveMethod


class tb_speed(TbCurveMethod):
    control = 'tb_speed'

    @classmethod
    def gdo_trig(cls):
        return 'tb.speed'
