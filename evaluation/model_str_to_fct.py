from typing import Literal

from analysis.ats import bounds_ats
from analysis.cbsa import bounds_cbsa_serialized
from analysis.cqf import bounds_cqf
from analysis.sp_nc import bounds_sp_serialized
from analysis.sp_old import bounds_sp_old
from analysis.sp_simple import bounds_sp_simple


def model_str_to_fct(model: str, default_return_types: Literal["delay", "queue", "both", "all"] = "delay"):
    model_to_fct = {
        "sp_old": bounds_sp_old,
        "sp_simple": bounds_sp_simple,
        "sp_nc": bounds_sp_serialized,
        "cbsa_nc": bounds_cbsa_serialized,
        "ats": bounds_ats,
        "cqf": bounds_cqf
    }

    if model.lower() not in model_to_fct:
        raise ValueError(f"model '{model}' not supported; available: {[x for x in model_to_fct.keys()]}")

    model_fct = model_to_fct[model.lower()]

    def return_fct(x, *y, **z):
        if "return_types" not in z:
            z["return_types"] = default_return_types
        return model_fct(x, *y, **z)

    return return_fct