class IaNativeError(Exception):
    pass


class ProgramGenerationError(IaNativeError):
    pass


class ProgramValidationError(IaNativeError):
    pass


class RunnerError(IaNativeError):
    pass
