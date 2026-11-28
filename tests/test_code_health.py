import glob
from scripts.check_code_health import check_file


def test_tldrgraph_code_health():
    """Ensures every file and function in tldrgraph/ obeys length & complexity limits."""
    files = sorted(glob.glob("tldrgraph/**/*.py", recursive=True))
    assert len(files) >= 12
    errors = []
    for filepath in files:
        f_errs, fn_errs = check_file(
            filepath,
            max_file_lines=400,
            max_func_lines=50,
            max_complexity=15,
        )
        errors.extend(f_errs)
        errors.extend(fn_errs)
    assert not errors, "\n".join(errors)
