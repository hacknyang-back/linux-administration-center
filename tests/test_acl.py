from lac.core.actions import acl as A


def test_parse_effective_default_and_norm():
    t = "user::rwx\nuser:www-data:rwx\t\t#effective:r-x\ngroup::r-x\nmask::r-x\nother::---\ndefault:group:adm:r--\n"
    e = A.parse(t)
    assert e[1] == {"scope": "access", "tag": "user", "name": "www-data", "perms": "rwx", "effective": "r-x"}
    assert e[-1]["scope"] == "default" and e[-1]["name"] == "adm"
    assert A.norm("rx") == "r-x" and A.norm("-") == "---" and A.norm("rwX") == "rwx"
    assert A._entry({"tag": "mask", "name": "", "perms": "r"}) == "m::r"
    assert A._entry({"tag": "user", "name": "bob", "perms": "rw"}, False) == "u:bob"
