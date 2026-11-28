


class ExternalServiceError(Exception):
    def __init__(self, service: str, detail: str) -> None:
        self.service = service
        super().__init__(detail)


class BiographyNotFoundError(ExternalServiceError):
    pass


class BiographyAlreadyExistsError(ExternalServiceError):
    pass


class BiographyServiceUnavailableError(ExternalServiceError):
    pass    

class BiographyBadResponseError(ExternalServiceError):
    pass