class IaError(Exception):
    pass


class IaSyntaxError(IaError):
    pass


class IaRuntimeError(IaError):
    pass
