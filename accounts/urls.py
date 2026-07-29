from django.urls import path
from .views import signup_view, SignupApiView, LogoutApiView, LoginNewApiView, SessionListApiView, SessionDeleteAPIView, \
    SessionDeleteAllApiView, SimpleUserLogin, RequestResetPasswordApiView, ConfirmResetPasswordApiView

app_name = 'accounts'

urlpatterns = [
    path('signup/', signup_view, name='signup'),
    path('signup-api/', SignupApiView.as_view(), name='signup_api'),
    path('login-user-api/', LoginNewApiView.as_view(), name='login_user'),
    path('logout-api/', LogoutApiView.as_view(), name='logout_user'),

    path('simple-user-login/', SimpleUserLogin.as_view(), name='simple-user-login'),

    # ~~~~~~ Session APIs ~~~~~~~~~~
    path('sessions-list-api/', SessionListApiView.as_view(), name='session_list'),
    path('sessions-delete-api/', SessionDeleteAPIView.as_view(), name='session_delete'),
    path('sessions-delete-all-api/', SessionDeleteAllApiView.as_view(), name='session_delete_all'),

    # Password Reset APIs
    path('request-password-reset/', RequestResetPasswordApiView.as_view(), name='request_password_reset'),
    path('confirm-password-reset/', ConfirmResetPasswordApiView.as_view(), name='confirm_password_reset'),
]

