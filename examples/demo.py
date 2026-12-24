from ia_native import execute_generated_code, generate_program, is_native_supported


if not is_native_supported():
    print("Ia Native nécessite Linux x86-64 ; exemple ignoré.")
    raise SystemExit(0)


result = execute_generated_code(
    generate_program(["Bonjour depuis le code machine x86-64 !\n"]),
    timeout=5,
)
if result.timed_out or result.exit_code != 0:
    raise SystemExit(1)
print(result.output, end="")
