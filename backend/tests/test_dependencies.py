import pytest
from operations.dependencies import check


@pytest.mark.parametrize('required,locked,valid', [
    ('Example_Name[extra]==1.2\n','example-name==1.2\n',True),
    ('example==1.2\n','example==1.3\n',False),
    ('example>=1.2\n','example==1.2\n',False),
    ('example==1.2\n','other==1.2\n',False),
    ('example==1.2\nexample==1.2\n','example==1.2\n',False),
])
def test_dependency_gate_rejects_drift_and_ranges(tmp_path,required,locked,valid):
    requirements, constraints = tmp_path/'requirements.txt',tmp_path/'constraints.txt'
    requirements.write_text(required)
    constraints.write_text(locked)
    if valid:
        check(requirements,constraints)
    else:
        with pytest.raises(ValueError):
            check(requirements,constraints)
