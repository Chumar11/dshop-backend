from rest_framework import serializers
from accounts.models import UserSession, Token
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password


class SignupSerializer(serializers.ModelSerializer):
    password1 = serializers.CharField(write_only=True, style={'input_type': 'password'})
    password2 = serializers.CharField(write_only=True, style={'input_type': 'password'})

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']

    def validate_username(self, value):
        # mimic UserCreationForm's clean_username (case-insensitive uniqueness)
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('A user with that username already exists.')
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('A user with that email already exists.')
        return value

    def validate(self, data):
        if data['password1'] != data['password2']:
            raise serializers.ValidationError({'password2': 'Passwords do not match'})
        # run Django's built-in password validators
        validate_password(data['password1'])
        return data

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email'),
            password=validated_data['password1']
        )
        return user

class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(required=True)
    password = serializers.CharField(required=True)

class CheckUserSerializer(serializers.Serializer):
    email = serializers.CharField(required=True)

class LogoutSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=70, required=True)

class SessionSerializer(serializers.ModelSerializer):
    token_value = serializers.SerializerMethodField()

    class Meta:
        model = UserSession
        fields = ['token', 'expire_date', 'user', 'user_agent', 'last_activity', 'ip', 'token_value']

    def get_token_value(self, obj):
        print(obj.token)
        value = Token.objects.filter(key=obj.token).first().key
        return value
