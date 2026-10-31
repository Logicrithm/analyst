from types import SimpleNamespace

import pandas as pd

from analyst.meanings import built_in, check_guess, meanings, read_codebook, trusted


def _c():
    f = pd.DataFrame({"sibsp": [0, 1, 0, 2] * 10, "embarked": list("SCQS") * 10, "fare": [7.25, 71.3, 8.05, 53.1] * 10})
    return SimpleNamespace(frame=f, names={c: c for c in f.columns})


def test_the_header_itself_gives_units_and_spelled_out_words():
    assert built_in("bill_length_mm") == {"name": "bill length", "unit": "millimetres", "by": "built-in"}
    assert built_in("qty")["name"] == "quantity" and built_in("tenure") is None


def test_a_codebook_in_any_simple_shape():
    cb = "| pclass | Ticket class | 1 = 1st, 2 = 2nd |\nsibsp: # of siblings / spouses aboard\nembarked,Port,\"C = Cherbourg, S = Southampton\""
    m = read_codebook(cb, {"pclass": "pclass", "sibsp": "sibsp", "embarked": "embarked"})
    assert m["columns"]["sibsp"]["name"] == "number of siblings / spouses aboard"
    assert m["codes"]["pclass"]["2"]["meaning"] == "2nd" and m["codes"]["embarked"]["S"]["meaning"] == "Southampton"


def test_a_guess_keeps_only_real_columns_and_real_values_and_is_never_trusted():
    raw = {"columns": [{"column": "embarked", "name": "port of boarding", "codes": {"S": "Southampton", "X": "made up"}},
                       {"column": "ghost", "name": "not a column"}, {"column": "fare", "name": "Fare"}]}
    g = check_guess(raw, _c())
    assert set(g["columns"]) == {"embarked"} and set(g["codes"]["embarked"]) == {"S"}
    m = meanings(_c(), codebook_text="sibsp: siblings or spouses aboard")
    m["columns"].update(g["columns"])
    t = trusted(m)
    assert "embarked" not in t["columns"] and t["columns"]["sibsp"]["by"] == "codebook"
