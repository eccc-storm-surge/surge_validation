from pathlib import Path

import pytest

from surge_validation.config import default_params

# scratch comparison against SSM output supplied from outside this repository
SWL_PATH = ("/home/olh001/MATLAB/detide/data/SSM_from_Natacha/SSM/RESPS/"
            "prep_for_ensemble_R_verif/surge_ensemble_jf2017.dat")

pytestmark = pytest.mark.skipif(
    not Path(SWL_PATH).exists(),
    reason=f"needs SSM output that is not in this repository: {SWL_PATH}",
)


def test():
    # compare_2_simulations left the detiding_validation package when that
    # package was flattened into the top level in a023856
    from surge_validation.surge_stats_entry import compare_2_simulations

    img_dir = Path("data/plots/rdsps_parallel_vs_operational_std_gamma_test_2017")

    compare_2_simulations(SWL_PATH, SWL_PATH, img_dir,
                          station_dict=default_params.station_dict,
                          label_new="Test", label_old="Test")


if __name__ == '__main__':
    test()