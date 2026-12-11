from gdo.audio.tb_timeline import TbCurveMethod


class tb_cutoff(TbCurveMethod):
    control = 'tb_cutoff'

    @classmethod
    def gdo_trig(cls):
        return 'tb.cutoff'
