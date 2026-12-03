"""Define role-based permissions for the news application."""

from rest_framework.permissions import BasePermission

from .models import User


class IsReader(BasePermission):
    """Allow access only to reader accounts."""

    def has_permission(self, request, view):
        """Check whether the authenticated user has the reader role."""
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.READER
        )


class IsJournalist(BasePermission):
    """Allow access only to journalist accounts."""

    def has_permission(self, request, view):
        """Check whether the authenticated user has the journalist role."""
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.JOURNALIST
        )


class IsEditor(BasePermission):
    """Allow access only to editor accounts."""

    def has_permission(self, request, view):
        """Check whether the authenticated user has the editor role."""
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.EDITOR
        )


class IsEditorOrJournalist(BasePermission):
    """Allow editors and journalists to access an API view."""

    def has_permission(self, request, view):
        """Check whether the user is an editor or journalist."""
        return (
            request.user.is_authenticated
            and request.user.role in (
                User.Role.EDITOR,
                User.Role.JOURNALIST,
            )
        )


class IsOwnerOrEditor(BasePermission):
    """Allow journalists to manage their own objects and editors any object."""

    def has_permission(self, request, view):
        """Check whether the user is an authenticated editor or journalist."""
        return (
            request.user.is_authenticated
            and request.user.role in (
                User.Role.EDITOR,
                User.Role.JOURNALIST,
            )
        )

    def has_object_permission(self, request, view, obj):
        """Allow editors or the journalist who owns the object."""
        if request.user.role == User.Role.EDITOR:
            return True

        return (
            request.user.role == User.Role.JOURNALIST
            and obj.author_id == request.user.id
        )


class IsArticleOwnerOrAssignedEditor(BasePermission):
    """Restrict article management to its journalist or assigned editor."""

    def has_permission(self, request, view):
        """Allow authenticated journalists and editors."""
        return (
            request.user.is_authenticated
            and request.user.role in (
                User.Role.EDITOR,
                User.Role.JOURNALIST,
            )
        )

    def has_object_permission(self, request, view, obj):
        """Check article ownership or the editor's publisher assignment."""
        if request.user.role == User.Role.EDITOR:
            return (
                obj.publisher_id is not None
                and obj.publisher.editors.filter(
                    pk=request.user.pk
                ).exists()
            )

        return (
            request.user.role == User.Role.JOURNALIST
            and obj.author_id == request.user.pk
        )
