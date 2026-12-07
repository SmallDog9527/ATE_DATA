import os
import re
import zipfile

# ATE tester detection keywords. The file header is matched in priority order.
# LBS is handled first because it requires both '8200' and 'LBS'.
_TESTER_PATTERNS: list[tuple[str, str]] = [
    ('ETS364', 'ETS364'),
    ('STS8300', 'STS8300'),
    ('STS8200', 'STS8200'),
    ('VG34', 'VG34'),
    ('T2K', '[Tester],T2K'),
    ('TMT', '[Tester],TMT'),
]


def detect_tester(filepath: str) -> str:
    """
    Detect the ATE tester type from the file header.

    Returns one of: STS8200, STS8300, ETS364, VG34, T2K, T2K_INT, TMT, LBS, UNKNOWN.
    """
    head: list[str] = []
    try:
        if filepath.lower().endswith('.zip'):
            with zipfile.ZipFile(filepath, 'r') as zf:
                csv_members = [m for m in zf.namelist() if m.lower().endswith('.csv')]
                target_member = csv_members[0] if csv_members else zf.namelist()[0]
                with zf.open(target_member) as f:
                    for _ in range(15):
                        line = f.readline().decode('utf-8', errors='ignore')
                        if not line:
                            break
                        head.append(line)
        else:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                head = [f.readline() for _ in range(15)]
    except Exception:
        return 'UNKNOWN'

    content = ''.join(head)
    content_lower = content.lower()
    norm_content = re.sub(r'[ \t]+', ' ', content)

    # Detect LBS STS8200 first: it must contain both '8200' and 'LBS' (e.g. S8200T001).
    if '8200' in content and 'LBS' in content:
        return 'LBS'

    # Heuristic for T2K data transferred via LBS:
    # If contains 'LBS' and no 8200, acco, sts8200, or ets mentions, identify as T2K
    if 'LBS' in content:
        if '8200' not in content and 'acco' not in content_lower and 'sts8200' not in content_lower and 'ets' not in content_lower:
            return 'T2K'

    if 'ETS' in content:
        return 'ETS364'

    if 'VG34' in content:
        return 'VG34'

    if 'T32' in filepath.upper():
        return 'T2K'

    if (
        'Tester Name :' in norm_content
        and 'Program Name :' in norm_content
        and 'Lot Number :' in norm_content
    ):
        if 'Board id :' in norm_content or 'Code Name :' in norm_content:
            return 'T2K_INT'
        return 'T2K'

    for tester_name, keyword in _TESTER_PATTERNS:
        if keyword in content or keyword in norm_content:
            return tester_name

    return 'UNKNOWN'


def detect_test_stage(filename: str, has_coords: bool) -> str:
    """
    Detect the displayed test type from parsed data content.

    Business rule: any dataset with valid wafer coordinates is CP; otherwise FT.
    The filename is intentionally ignored so tokens such as FT/PT/RT do not
    override the actual data shape.
    """
    if 'QA' in filename.upper():
        return 'QA'
    return 'CP' if has_coords else 'FT'
