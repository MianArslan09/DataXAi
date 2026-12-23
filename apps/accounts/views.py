from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenBlacklistSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenViewBase

from .login_limits import WAIT_ATTRIBUTE
from .serializers import UserSerializer


class LoginLimited(APIException):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "login_limited"

    def __init__(self, wait):
        minutes = -(-wait // 60)
        unit = "minute" if minutes == 1 else "minutes"
        # A list, because the project handler prefixes a plain string with "detail:".
        super().__init__([f"Too many failed sign-in attempts. Try again in {minutes} {unit}."])
        self.wait = wait  # DRF turns this into the Retry-After header.


class LoginView(TokenObtainPairView):
    """POST /api/auth/token/ - login. 429 once the failed-attempt limit is reached."""

    def post(self, request, *args, **kwargs):
        try:
            return super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            wait = getattr(request, WAIT_ATTRIBUTE, None)
            if wait is None:
                raise
            raise LoginLimited(wait) from None


class LogoutView(TokenViewBase):
    """POST /api/auth/logout/ - cancel this session's refresh token.

    Needs only the refresh token, so signing out works after the access token expired.
    An expired or already cancelled token also returns 200: that session is over.
    """

    serializer_class = TokenBlacklistSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError:
            pass
        return Response({}, status=status.HTTP_200_OK)


class MeView(APIView):
    """GET /api/auth/me/ - who am I and what role am I. The dashboard
    (Volume 11) uses this once at login to decide which of the five
    views to show/hide, rather than re-deriving role from the JWT payload
    on the frontend."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
