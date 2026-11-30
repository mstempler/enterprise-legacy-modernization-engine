"""Translate only the external statements of the two frozen COBOL programs."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evidence/baseline/original/legacy"
PROGRAMS = ("CUSTMNT", "DEBTBRW")
AIDS = dict(Enter="E", CLEAR="C", PF3="3", PF4="4", PF5="5", PF6="6", PF8="8")
CUSTOMER_INPUT = ("CID", "NAM", "ADR", "CTY", "STT", "ZIP", "PHN")
BROWSE_OUTPUT = ("ACC", "CUS", "CNM", "CAD", "CCT", "CST", "CZP", "CPH",
                 "BAL", "MIN", "PMT", "DUE", "ASD", "DLQ", "HDT", "HAC", "HOU", "HNT")
CONTACT_HOSTS = ("H-NAME", "H-STREET", "H-CITY", "H-STATE", "H-ZIP", "H-PHONE")
CURSOR_HOSTS = ("H-ACCOUNT", "H-CID", *CONTACT_HOSTS, "H-BALANCE", "H-MINIMUM",
                "H-PAID", "H-DUE", "H-AS-OF", "H-DAYS-LATE")


def fixed_body(path):
    lines = path.read_text(encoding="ascii").splitlines()
    if any(line and (len(line) > 72 or line[6:7] not in (" ", "*")) for line in lines):
        raise ValueError(f"Unsupported fixed-format record in {path}")
    return "\n".join(
        ("*> " if line[6:7] == "*" else "") + line[7:]
        for line in lines
    )


def emit(operation, outputs=(), inputs=()):
    lines = [f"DISPLAY '{operation}'"]
    lines.extend(f"DISPLAY {field}" for field in outputs)
    for field in inputs:
        if field in {
            "SQLCODE", "SQLERRD(3)", "H-VERSION", "S-VERSION", "EIBCALEN",
            "CICS-RESULT", "H-BALANCE", "H-MINIMUM", "H-PAID", "H-DAYS-LATE",
        }:
            lines.extend(("ACCEPT ADAPTER-LINE", f"COMPUTE {field} = FUNCTION NUMVAL(ADAPTER-LINE)"))
        else:
            lines.append(f"ACCEPT {field}")
    return lines


def replace_exec(kind, statement, customer):
    inputs = CUSTOMER_INPUT if customer else ("ACC",)
    outputs = CUSTOMER_INPUT if customer else BROWSE_OUTPUT
    session = ("S-CID", "S-VERSION", "S-DELETE") if customer else ("S-ACCOUNT", "S-EVENT")
    if kind == "SQL":
        if statement in ("INCLUDE CUSTHOST", "INCLUDE CARDHOST"):
            return [f'COPY "{statement.split()[1]}".']
        if statement == "INCLUDE SQLCA":
            return ["01 SQLCODE PIC S9(9) COMP.", "01 SQLCA.",
                    "   02 SQLERRD PIC S9(9) COMP OCCURS 6."]
        if statement.startswith("DECLARE ELIGIBLE CURSOR FOR "):
            return []
        if statement.startswith("SELECT FULL_NAME, "):
            return emit("db2.read", ("H-CID",), ("SQLCODE", *CONTACT_HOSTS, "H-VERSION"))
        if statement.startswith("INSERT INTO PORT.CUSTOMER "):
            return emit("db2.create", ("H-CID", *CONTACT_HOSTS), ("SQLCODE", "SQLERRD(3)"))
        if statement.startswith("UPDATE PORT.CUSTOMER SET FULL_NAME = "):
            return emit("db2.update", ("H-CID", "H-VERSION", *CONTACT_HOSTS), ("SQLCODE", "SQLERRD(3)"))
        if statement.startswith("UPDATE PORT.CUSTOMER SET ACTIVE_CD = "):
            return emit("db2.retire", ("H-CID", "H-VERSION"), ("SQLCODE", "SQLERRD(3)"))
        if statement == "OPEN ELIGIBLE":
            return emit("db2.open", ("REQUEST-MODE", "REQUEST-ACCOUNT"), ("SQLCODE",))
        if statement.startswith("FETCH ELIGIBLE INTO "):
            return emit("db2.fetch", (), ("SQLCODE", *CURSOR_HOSTS))
        if statement == "CLOSE ELIGIBLE":
            return emit("db2.close", (), ("SQLCODE",))
    if kind == "CICS":
        if statement.startswith("RECEIVE MAP("):
            return emit("cics.receive", (), ("CICS-RESULT", *(f"{f}I" for f in inputs))) + [
                f"IF {f}I = SPACES MOVE ZERO TO {f}L ELSE "
                f"COMPUTE {f}L = FUNCTION LENGTH(FUNCTION TRIM({f}I TRAILING)) END-IF" for f in inputs
            ]
        if statement.startswith("SEND MAP("):
            return emit("cics.send", tuple(f"{f}O" for f in outputs) + ("MSGO",), ("CICS-RESULT",))
        if statement.startswith("RETURN TRANSID("):
            return emit("cics.resume", session) + ["STOP RUN"]
        if statement == "RETURN":
            return emit("cics.end") + ["STOP RUN"]
        if statement == "SYNCPOINT RESP(CICS-RESULT)":
            return emit("cics.commit", (), ("CICS-RESULT",))
        if statement == "SYNCPOINT ROLLBACK RESP(CICS-RESULT)":
            return emit("cics.rollback", (), ("CICS-RESULT",))
        if statement == "ABEND ABCODE('CMRB')":
            return emit("cics.abend") + ["STOP RUN"]
    if kind == "DLI":
        if statement == "SCHD PSB(COLLPSB) NODHABEND":
            return emit("ims.schedule", (), ("DIBSTAT",))
        if statement.startswith("GU USING PCB(1) "):
            return emit("ims.gu", ("H-ACCOUNT",), ("DIBSTAT", "ACCOUNT-ROOT"))
        if statement.startswith("GNP USING PCB(1) "):
            return emit("ims.gnp", ("S-EVENT",), ("DIBSTAT", "COLLECTION-EVENT"))
        if statement == "TERM":
            return emit("ims.term", (), ("DIBSTAT",))
    raise ValueError(f"Unsupported {kind} {statement}")


def translate(program):
    customer = program == "CUSTMNT"
    source = fixed_body(SOURCE / "cobol" / f"{program}.cbl")
    # The frozen subset contains no continued literals or EXEC commands in comments.
    pattern = r"EXEC (SQL|CICS|DLI)\s+(.*?)\s+END-EXEC(\.)?"
    def replace(match):
        kind, statement, period = match.groups()
        lines = replace_exec(kind, " ".join(statement.split()), customer)
        if period and lines and not lines[-1].endswith("."):
            lines[-1] += "."
        return "\n    ".join(lines)

    source = re.sub(pattern, replace, source, flags=re.S)
    source = re.sub(r"COPY (CUSTSET|DEBTSET|COLLSEG)\.", r'COPY "\1".', source)
    aids = "\n".join(f"78 DFH{key.upper()} VALUE '{value}'." for key, value in AIDS.items())
    source = source.replace("COPY DFHAID.", aids)
    source = source.replace("DFHRESP(NORMAL)", "0").replace("DFHRESP(MAPFAIL)", "36")
    setup = (
        "01 ADAPTER-LINE PIC X(128).\n"
        "01 EIBAID PIC X.\n01 EIBCALEN PIC S9(4) COMP.\n01 DIBSTAT PIC X(2)."
    )
    source = source.replace("LINKAGE SECTION.", setup)
    session = ("S-TAG", "S-CID", "S-VERSION", "S-DELETE") if customer else ("S-TAG", "S-ACCOUNT", "S-EVENT")
    handshake = ["ACCEPT EIBAID", *emit("cics.start", (), ("EIBCALEN", *session)),
                 "MOVE SESSION-DATA TO DFHCOMMAREA"]
    source = source.replace("MAIN-LOGIC.", "MAIN-LOGIC.\n    " + "\n    ".join(handshake))
    source = re.sub(r'^([ ]*)COPY "(\w+)"\.', lambda match:
                    "\n" + fixed_body(SOURCE / "copybooks" / (match[2] + ".cpy")),
                    source, flags=re.M)
    return source + "\n"


def build(directory):
    import shutil
    import subprocess

    compiler = shutil.which("cobc")
    if not compiler:
        raise FileNotFoundError("cobc is unavailable")
    directory.mkdir(parents=True, exist_ok=True)
    programs = {}
    for program in PROGRAMS:
        source = directory / (program + ".cbl")
        binary = directory / (program + (".exe" if __import__("os").name == "nt" else ""))
        source.write_text(translate(program), encoding="ascii")
        subprocess.run([compiler, "-x", "-free", "-std=ibm", "-o", str(binary), str(source)],
                       check=True, timeout=60)
        programs[program] = binary.resolve()
    return programs
