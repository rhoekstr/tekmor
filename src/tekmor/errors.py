"""What can go wrong, named so that an app can tell one problem from another."""


class TekmorError(Exception):
    """Every error Tekmor raises on purpose."""


class CatalogError(TekmorError, ValueError):
    """The items cannot be made into a menu, such as two items with one ID."""


class SavedMenuError(TekmorError, ValueError):
    """A saved menu is damaged, too new, or made with another embedding model."""


class ModelError(TekmorError, RuntimeError):
    """The model could not be reached or did not answer."""


class UnusableReplyError(ModelError):
    """The model answered, but not with something usable. A smaller or different question may work."""


class RefusalError(UnusableReplyError):
    """The model declined. Asking the same thing again will not help."""


class TooLongError(UnusableReplyError):
    """The reply hit its length limit."""


class ContextFullError(UnusableReplyError):
    """The prompt is too long for the model."""


class GarbledReplyError(UnusableReplyError):
    """The reply was not the JSON that was asked for."""
