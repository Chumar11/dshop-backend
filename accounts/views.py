from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.utils.timezone import now

from datetime import timedelta
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from accounts.authentication import CustomTokenAuthentication
from .models import Token, UserSession
from .serializers import SignupSerializer, LoginSerializer, LogoutSerializer, SessionSerializer
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
import logging

logger = logging.getLogger("debug")


# Create your views here.
def signup_view(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('/dashboard')
    else:
        form = UserCreationForm()
    return render(request, 'accounts/signup.html', {'form': form})

class SignupApiView(APIView):
    permission_classes = (AllowAny,)
    
    def post(self, request, *args, **kwargs):
        serializer = SignupSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            return Response({
                "data": {
                    "username": user.username,
                    "email": user.email,
                    "message": "User created successfully"
                },
                "success": 1
            }, status=status.HTTP_201_CREATED)
        return Response({
            "data": serializer.errors,
            "success": 0
        }, status=status.HTTP_400_BAD_REQUEST)

class LoginApiView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request, *args, **kwargs):
        try:
            data = request.data.get("data")

            serializer = LoginSerializer(data=data)
            if serializer.is_valid():
                email = serializer.validated_data.get("email")
                password = serializer.validated_data.get("password")
                user = User.objects.filter(email=email, is_active=True).first()
                if user and user.check_password(password):
                    token = Token.objects.get_or_create(user=user)[0]
                    token = token.first()
                    return Response({
                        'data': {
                            'username': user.username,
                            'email': user.email,
                            'token': token.key,
                            'is_admin': user.is_superuser
                        },
                        'success': 1
                    })
                else:
                    return Response({
                        'data': {
                            'message': 'User not found'
                        },
                        'success': 0
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    'data': {
                        'message': serializer.errors
                    },
                    'success': 0
                }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.debug(f"Exception Occured - {e}")
            return Response({
                'data': {
                    'message': 'Something went wrong'
                },
                'success': 0
            }, status=status.HTTP_400_BAD_REQUEST)


class LogoutApiView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request, *args, **kwargs):
        try:
            data = request.data.get("data")
            serializer = LogoutSerializer(data=data)
            if serializer.is_valid():
                token = serializer.validated_data.get('token')
                Token.objects.filter(key=token).first().delete()
                return Response({
                    'data': {
                        'message': 'User successfully logged out'
                    },
                    'success': 1
                })
            else:
                return Response({
                    'data': {
                        'message': serializer.errors
                    },
                    'success': 0
                }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.debug(f"Exception Occured - {e}")
            return Response({
                'data': {
                    'message': 'Something went wrong'
                },
                'success': 0
            }, status=status.HTTP_400_BAD_REQUEST)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LoginNewApiView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request, *args, **kwargs):
        try:
            data = request.data.get("data")
            print(data)
            print(f"SESSION KEY -{request.META['HTTP_USER_AGENT']}")
            serializer = LoginSerializer(data=data)
            if serializer.is_valid():
                print("Test")
                email = data.get("email")
                password = serializer.validated_data.get("password")
                print(f"Email - {email}")
                if "@" in email:
                    user = User.objects.filter(email=email, is_active=True).first()
                else:
                    user = User.objects.filter(username=email, is_active=True).first()
                group_list = []

                #  -----------------------------------------------------------------------------------------------------
                #  -----------------------------------------------------------------------------------------------------
                if user and user.check_password(password):
                    for group in user.groups.all():
                        group_list.append(group.name)
                    try:
                        user_otp_flag = False   # user_otp_flag = UserOTP.objects.filter(user=user).first().flag
                        admin_enabled = False   # admin_enabled = UserOTP.objects.filter(user=user).first().admin_enables
                    except:
                        admin_enabled = False
                        user_otp_flag = False
                    print(f"Admin Enabled - {admin_enabled}\n User OTp - {user_otp_flag}")
                    # if username and password is correct and user has 2fa enabled
                    # it should redirect to the page for entering the 2fa password
                    if user_otp_flag or admin_enabled:
                        return Response({
                            'data': {
                                'user_i': user.id,
                                'message': "2FA Enabled for the user",
                                'user_otp_flag': user_otp_flag,
                                'admin_enabled': admin_enabled
                            }
                        })
                    else:
                        token = Token.objects.create(user=user)
                        try:
                            UserSession.objects.create(
                                token=token,
                                expire_date=now() + timedelta(days=1),
                                user=user,
                                user_agent=request.META['HTTP_USER_AGENT'],
                                last_activity=now(),
                                ip=request.META['REMOTE_ADDR'],
                            )
                        except Exception as e:
                            print(f"SESSION NOT CREATED - {str(e)}")
                        return Response({
                            'data': {
                                'username': user.username,
                                'email': user.email,
                                'token': token.key,
                                'is_admin': user.is_superuser,
                                'user_id': user.id,
                                'groups': group_list,
                            },
                            'success': 1
                        })

                else:
                    return Response({
                        'data': {
                            'message': 'User not found'
                        },
                        'success': 0
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    'data': {
                        'message': serializer.errors
                    },
                    'success': 0
                }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.debug(f"Exception Occured - {e}")
            return Response({
                'data': {
                    'message': str(e)
                },
                'success': 0
            }, status=status.HTTP_400_BAD_REQUEST)

# Request Password Reset
class RequestResetPasswordApiView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request):
        try:
            email = request.data.get("email")
            user = User.objects.filter(email=email, is_active=True).first()
            if not user:
                return Response({
                    "data": {"message": "User with this email not found"},
                    "success": 0
                }, status=status.HTTP_400_BAD_REQUEST)

            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            # Normally: send via email
            return Response({
                "data": {
                    "uid": uid,
                    "token": token,
                    "message": "Password reset token generated (use this in confirm API)"
                },
                "success": 1
            })
        except Exception as e:
            return Response({
                "data": {"message": str(e)},
                "success": 0
            }, status=status.HTTP_400_BAD_REQUEST)


# -------------------------------------------------------------------
# Confirm Password Reset
class ConfirmResetPasswordApiView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request):
        try:
            uidb64 = request.data.get("uid")
            token = request.data.get("token")
            new_password = request.data.get("new_password")

            if not uidb64 or not token or not new_password:
                return Response({
                    "data": {"message": "uid, token, and new_password are required"},
                    "success": 0
                }, status=status.HTTP_400_BAD_REQUEST)

            try:
                uid = force_str(urlsafe_base64_decode(uidb64))
                user = User.objects.get(pk=uid)
            except Exception:
                return Response({
                    "data": {"message": "Invalid UID"},
                    "success": 0
                }, status=status.HTTP_400_BAD_REQUEST)

            if not default_token_generator.check_token(user, token):
                return Response({
                    "data": {"message": "Invalid or expired token"},
                    "success": 0
                }, status=status.HTTP_400_BAD_REQUEST)

            user.set_password(new_password)
            user.save()

            return Response({
                "data": {"message": "Password reset successful"},
                "success": 1
            })
        except Exception as e:
            return Response({
                "data": {"message": str(e)},
                "success": 0
            }, status=status.HTTP_400_BAD_REQUEST)

class SessionListApiView(APIView):
    authentication_classes = ([CustomTokenAuthentication, ])
    permission_classes = ([IsAuthenticated, ])

    def get(self, request):
        try:
            # print(request.META.get('REMOTE_ADDR'))
            if request.user.is_superuser:
                session_list = UserSession.objects.all()
                serializer = SessionSerializer(session_list, many=True, context={'request': request})
                print(serializer.data)
                return Response({
                    'data': serializer.data,
                    'status': True
                })
            else:
                session_list = UserSession.objects.filter(user=request.user)
                serializer = SessionSerializer(session_list, many=True, context={'request': request})
                return Response({
                    'data': serializer.data,
                    'status': True
                })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


class SessionDeleteAPIView(APIView):
    authentication_classes = ([CustomTokenAuthentication, ])
    permission_classes = ([IsAuthenticated, ])

    def post(self, request):
        try:
            token = request.data['data']['token']
            print(token)
            if Token.objects.filter(key=token).exists():
                Token.objects.filter(key=token).first().delete()
                return Response({
                    'data': {
                        'message': 'Token and Session deleted Successfully',
                        'status': True
                    }
                })
            else:
                return Response({
                    'data': {
                        'message': 'Invalid token or Token not exist',
                        'status': False
                    }
                })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e)
                }
            })


class SessionDeleteAllApiView(APIView):
    authentication_classes = ([CustomTokenAuthentication, ])
    permission_classes = ([IsAuthenticated, ])

    def post(self, request):
        try:
            if request.user.is_superuser:
                Token.objects.all().delete()
            else:
                Token.objects.filter(user=request.user).delete()
            return Response({
                'data': {
                    'message': 'All Sessions deleted sucessfully',
                    'status': True
                }
            })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e)
                }
            })




# -- Simple Login with User OTP and Cookies Stored --
class SimpleUserLogin(APIView):
    def post(self, request, *args, **kwargs):
        try:
            data = request.data.get("data")
            print(data)
            print(f"SESSION KEY -{request.META['HTTP_USER_AGENT']}")
            serializer = LoginSerializer(data=data)
            if serializer.is_valid():
                print("Test")
                email = data.get("email")
                password = serializer.validated_data.get("password")
                print(f"Email - {email}")
                if "@" in email:
                    user = User.objects.filter(email=email, is_active=True).first()
                else:
                    user = User.objects.filter(username=email, is_active=True).first()
                group_list = []

                #  -----------------------------------------------------------------------------------------------------
                #  -----------------------------------------------------------------------------------------------------
                if user and user.check_password(password):
                    for group in user.groups.all():
                        group_list.append(group.name)
                    token = Token.objects.create(user=user)
                    try:
                        UserSession.objects.create(
                            token=token,
                            expire_date=now() + timedelta(days=1),
                            user=user,
                            user_agent=request.META['HTTP_USER_AGENT'],
                            last_activity=now(),
                            ip=request.META['REMOTE_ADDR'],
                        )
                    except Exception as e:
                        print(f"SESSION NOT CREATED - {str(e)}")
                    return Response({
                        'data': {
                            'username': user.username,
                            'email': user.email,
                            'token': token.key,
                            'is_admin': user.is_superuser,
                            'user_id': user.id,
                            'groups': group_list,
                        },
                        'success': 1
                    })
                else:
                    return Response({
                        'data': {
                            'message': 'User not found'
                        },
                        'success': 0
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    'data': {
                        'message': serializer.errors
                    },
                    'success': 0
                }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.debug(f"Exception Occured - {e}")
            return Response({
                'data': {
                    'message': str(e)
                },
                'success': 0
            }, status=status.HTTP_400_BAD_REQUEST)


