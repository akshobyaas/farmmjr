from django.contrib.auth import get_user_model
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .serializers import (
    RegisterSerializer, UserPublicSerializer, ProfileSerializer, CustomTokenObtainPairSerializer,
    ResendVerificationSerializer, EmailVerificationConfirmSerializer, ChangeUnverifiedEmailSerializer,
    PasswordResetRequestSerializer, PasswordResetConfirmSerializer, FindAccountSerializer,
    AccountDeleteSerializer,
)
from .permissions import IsProfileOwner
from .throttles import LoginRateThrottle, RegisterRateThrottle, PasswordResetRateThrottle
from .utils import send_verification_email, send_password_reset_email, send_account_found_email


def blacklist_all_tokens(user):
    """Revoke every refresh token issued to `user`: one read and one bulk
    insert, however many logins have built up (not two queries per token)."""
    pending = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in pending], ignore_conflicts=True
    )


User = get_user_model()


class RegisterView(generics.CreateAPIView):
    """
    Public registration endpoint.
    Throttled tightly (5/min) since registration spam/abuse is a real attack surface.
    """
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RegisterRateThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        send_verification_email(user)
        return Response(
            {
                "detail": "Account created. Please check your email to verify your account.",
                "user": UserPublicSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CustomTokenObtainPairView(TokenObtainPairView):
    """Login endpoint — issues access + refresh token pair. Throttled against brute force."""
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]


class LogoutView(APIView):
    """
    Logout = blacklist the refresh token so it can never be used again,
    even if it hasn't expired yet.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response({"detail": "Refresh token is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            token = RefreshToken(refresh_token)
            # Phase 19 audit fix -- previously this blacklisted ANY refresh
            # token in the request body, as long as the caller had a valid
            # access token of their own (from ANY account). That let an
            # authenticated user force-logout someone else's session just by
            # supplying that other user's refresh token. Only ever blacklist
            # a refresh token that belongs to the caller.
            if str(token.get("user_id")) == str(request.user.id):
                token.blacklist()
        except TokenError:
            pass
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class MeView(APIView):
    """'Who am I' — confirms the access token works and returns only the caller's own data."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserPublicSerializer(request.user).data)


class ProfileDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, edit, or delete a user profile by ID.
    Deliberately built to look up ANY user by primary key, not just
    request.user — this is what makes the object-level authorization check
    in IsProfileOwner meaningful and testable.
    """
    queryset = User.objects.all()
    serializer_class = ProfileSerializer
    permission_classes = [permissions.IsAuthenticated, IsProfileOwner]

    def destroy(self, request, *args, **kwargs):
        """
        Self-service account deletion. A hard delete -- every user-linked
        model already cascades on_delete=CASCADE by design (see
        scans.models.ScanHistory's "right to erasure" comment), so this is
        already a full erasure with no extra cascade logic needed here.
        Requires the caller's own password (AccountDeleteSerializer) since
        this is irreversible, and blacklists every refresh token this
        account has ever been issued so a stale token already held by the
        frontend can't authenticate afterward.
        """
        instance = self.get_object()  # enforces IsProfileOwner
        serializer = AccountDeleteSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        blacklist_all_tokens(instance)

        self.perform_destroy(instance)
        return Response({"detail": "Account deleted."}, status=status.HTTP_200_OK)


class ResendVerificationView(APIView):
    """
    Resends the verification email.
    Uses the exact same 'always generic' response pattern as password reset.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = ResendVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            user = User.objects.get(email__iexact=email)
            if not user.is_verified:
                send_verification_email(user)
        except User.DoesNotExist:
            pass

        return Response(
            {"detail": "If an account with that email exists and is unverified, a new link has been sent."},
            status=status.HTTP_200_OK,
        )


class VerifyEmailConfirmView(APIView):
    """Confirms a user's email using the uid/token pair from the verification link."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        user.is_verified = True
        user.save(update_fields=["is_verified"])
        return Response({"detail": "Email verified successfully. You can now log in."}, status=status.HTTP_200_OK)


class ChangeUnverifiedEmailView(APIView):
    """
    Corrects a typo'd registration email before the account is verified.
    Requires username + password (not the old email) to prove ownership --
    see ChangeUnverifiedEmailSerializer. Reuses the password-reset throttle
    scope since this is the same class of sensitive, unauthenticated,
    account-mutating endpoint.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = ChangeUnverifiedEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        user.email = serializer.validated_data["new_email"]
        user.save(update_fields=["email"])
        send_verification_email(user)
        return Response(
            {"detail": "Email updated. A new verification link has been sent to the new address."},
            status=status.HTTP_200_OK,
        )


class PasswordResetRequestView(APIView):
    """
    'Forgot password' entry point.
    ALWAYS returns the same generic message, whether or not the email exists.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            user = User.objects.get(email__iexact=email)
            send_password_reset_email(user)
        except User.DoesNotExist:
            pass

        return Response(
            {"detail": "If an account with that email exists, a password reset link has been sent."},
            status=status.HTTP_200_OK,
        )


class FindAccountView(APIView):
    """
    'Forgot username' entry point.
    Deliberately tells the caller whether the email has an account --
    unlike PasswordResetRequestView, which stays generic on purpose. A
    reset link is a credential-adjacent secret (it can change the
    account's password); a username on its own isn't, so the clearer,
    more honest message was chosen here instead of anti-enumeration
    protection.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = FindAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            user = User.objects.get(email__iexact=email)
            send_account_found_email(user)
            detail = "We've sent the username for this email to your inbox."
        except User.DoesNotExist:
            detail = "No account is associated with this email address."

        return Response({"detail": detail}, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """
    Sets the new password using the uid/token pair from the reset email.
    The token is single-use by construction: Django's default_token_generator
    folds the password hash into its signature, so this exact token becomes
    invalid the instant the password below is set.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        # Log out every existing session: a reset often follows a lost or
        # compromised device, so refresh tokens issued before it must stop
        # working now instead of living out their 7-day lifetime.
        blacklist_all_tokens(user)
        return Response({"detail": "Password reset successfully. You can now log in with your new password."}, status=status.HTTP_200_OK)
