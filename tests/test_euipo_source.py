"""Parse tiny fixture files shaped exactly like the EUIPO open data."""
import datetime as dt
import gzip
import zipfile

from tmsearch.sources.euipo import EuipoSource, FilingDateEstimator

TM_CSV = '''"appli_code","euipo_owner_code","receiving_date","Nice_class","date_grant","date_expi"
"000000100   ","0000000003",2005-01-10,"3",2006-01-01,2025-01-10
"000000100   ","0000000003",2005-01-10,"16",2006-01-01,2025-01-10
"000000200   ","0000000004",2006-06-01,"25",2007-01-01,2016-06-01
"000000400   ","0000000005",2019-06-01,"9",2019-12-01,NA
"W01487127   ","0000000005",2019-06-01,"9",2019-12-01,2029-06-01
'''
GANDS = '''"appli_code","tm_verbal_element","Nice_class","product_desc","serie"
100,"KLEENEX",3,"Tissues.",1
100,"KLEENEX",16,"Paper.",1
200,"ZARA",25,"Clothing.",1
300,"OLDAPP",9,"Software.",1
450,"NEWAPP",9,"Software.",1
'''


def make(tmp_path):
    with gzip.open(tmp_path / "tm.csv.gz", "wt") as f:
        f.write(TM_CSV)
    with zipfile.ZipFile(tmp_path / "TM_GANDS.zip", "w") as z:
        z.writestr("tm_gands_1.csv", GANDS)
        z.writestr("number_of_lines.csv", "File;number of lines\ntm_gands_1.csv;5\n")
    return EuipoSource(data_dir=tmp_path)


def test_records_status_and_classes(tmp_path):
    recs = {r.source_id: r for r in make(tmp_path).iter_records()}
    assert set(recs) == {"000000100", "000000200", "000000300", "000000450"}   # verbal only
    k = recs["000000100"]
    assert k.mark_text == "KLEENEX" and k.nice_classes == [3, 16]
    assert k.status == "registered" and k.is_live and k.filing_date == dt.date(2005, 1, 10)
    assert recs["000000200"].status == "expired" and not recs["000000200"].is_live
    # not in tm.csv -> filing date estimated from neighbouring application numbers
    old, new = recs["000000300"], recs["000000450"]
    assert old.filing_date_estimated and new.filing_date_estimated
    assert old.status == "ended" and not old.is_live
    assert new.status == "pending" and new.is_live
    assert all(r.mark_type is None for r in recs.values())
    assert k.goods == {3: "Tissues.", 16: "Paper."}           # goods wording per class


def test_sample_is_deterministic(tmp_path):
    src = make(tmp_path)
    a = [r.source_id for r in src.iter_records(limit=2)]
    b = [r.source_id for r in src.iter_records(limit=2)]
    assert a == b and len(a) == 2


def test_estimator_monotone():
    est = FilingDateEstimator([(i, dt.date(2000, 1, 1) + dt.timedelta(days=i)) for i in range(0, 10000, 7)], bucket=50)
    assert est(100) <= est(5000) <= est(9000)
