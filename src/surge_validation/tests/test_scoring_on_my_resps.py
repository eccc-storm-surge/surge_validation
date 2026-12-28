from pathlib import Path

import pytest

from surge_validation.config import default_params

# scratch comparison against detiding output that lives outside this repository
SWL_PATH_OLD = ("/home/olh001/MATLAB/detide/data/"
                "data_for_scoring_resps_experimental_2018041700_2018072000/"
                "surge_resps_experimental.dat")
SWL_PATH_NEW = ("/home/olh001/MATLAB/detide/data/"
                "data_for_scoring_resps_parallel_2018041700_2018072000/"
                "surge_resps_parallel.dat")

pytestmark = pytest.mark.skipif(
    not (Path(SWL_PATH_OLD).exists() and Path(SWL_PATH_NEW).exists()),
    reason=f"needs detiding output that is not in this repository: {SWL_PATH_OLD}",
)


def test():
    # compare_2_simulations left the detiding_validation package when that
    # package was flattened into the top level in a023856
    from surge_validation.surge_stats_entry import compare_2_simulations

    img_dir = Path("data/plots/resps_parallel_vs_experimental_std_gamma_test_2017")

    compare_2_simulations(SWL_PATH_OLD, SWL_PATH_NEW, img_dir,
                          station_dict=default_params.station_dict,
                          label_new="RESPS parallel", label_old="RESPS experimental")


if __name__ == '__main__':
    test()