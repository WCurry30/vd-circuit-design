def generic_prompts(requirement, uid_hint, iteration=1, previous_spice=None, feedback=None):
    """Remove family guidance while retaining the shared execution contract."""
    system = ('You are a circuit designer. Generate one complete Ngspice circuit. '
              'Return only one fenced ```spice``` block. Follow the shared public '
              'interface and model catalog; do not define local device models or subcircuits.')
    user = f'Requirement:\n{requirement}\n\nComponent hints:\n{uid_hint or "(none)"}'
    if previous_spice and feedback:
        user += f'\n\nPrevious candidate:\n{previous_spice}\nFeedback:\n{feedback}\nReturn a complete corrected deck.'
    return system, user
