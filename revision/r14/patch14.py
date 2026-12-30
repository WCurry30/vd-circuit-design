from pathlib import Path

p = Path(__file__).resolve().parent
for f in p.glob("*.py"):
    if f.name.endswith("14.py"):
        continue
    s = f.read_text()
    if "revision/development" in s:
        f.write_text(s.replace("revision/development", "revision/r14/development"))
d = p / "development"
f = d / "netlist_engine.py"
s = f.read_text()
a = s.index("        # ---", s.index("spice_code = clean_preserving_definitions"))
b = s.index("        return spice_code", a)
f.write_text(s[:a] + "        # Preserve duplicate references for common validation and feedback.\n" + s[b:])
f = d / "shared_spice_evaluator.py"
s = (
    f.read_text()
    .replace('".plot", ".print",', '".plot", ".print", ".probe",')
    .replace("    first_content = True", "    skip_continuation = False\n    first_content = True")
    .replace(
        '        if directive == ".control":',
        """        if skip_continuation and stripped.startswith("+"):
            continue
        if stripped and not stripped.startswith("*"):
            skip_continuation = directive in forbidden_directives
        if directive == ".control":""",
    )
)
f.write_text(s)
f = d / "unified_benchmark.py"
s = (
    f.read_text()
    .replace(
        "    for line in sanitized.splitlines():", "    refs = set()\n    for line in sanitized.splitlines():"
    )
    .replace(
        "    models = '\\n'.join",
        """        if not name.startswith('.'):
            if name.upper() in refs:
                raise ValueError(f'duplicate instance reference: {name}. Assign unique names to distinct devices.')
            refs.add(name.upper())
    models = '\\n'.join""",
    )
)
f.write_text(s)
