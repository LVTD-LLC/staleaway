from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

from core import waitlist


class InviteOnlyAccountAdapter(DefaultAccountAdapter):
    """New accounts need an invitation; existing accounts sign in as before."""

    def is_open_for_signup(self, request):
        return waitlist.entry_for_request(request) is not None


class InviteOnlySocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return waitlist.entry_for_request(request) is not None
