from gdo.audio.tb_timeline import TbCurveMethod


class tb_distortion(TbCurveMethod):
    control = 'tb_distortion'

    @classmethod
    def gdo_trig(cls):
        return 'tb.distortion'
