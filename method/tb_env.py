from gdo.audio.tb_timeline import TbCurveMethod


class tb_env(TbCurveMethod):
    control = 'tb_env'

    @classmethod
    def gdo_trig(cls):
        return 'tb.env'
