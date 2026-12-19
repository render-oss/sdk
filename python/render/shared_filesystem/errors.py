from render.client.errors import ClientError


class SharedFilesystemNotFoundError(ClientError):
    """
    No shared filesystem exists with the given filesystem ID.
    """

    pass


class SharedFilesystemInUseError(ClientError):
    """
    Delete failed because the shared filesystem is currently in use.
    """

    pass
