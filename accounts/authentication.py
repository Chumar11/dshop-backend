from rest_framework.authentication import TokenAuthentication
from .models import Token
from rest_framework.exceptions import AuthenticationFailed


class CustomTokenAuthentication(TokenAuthentication):
    '''
    Expiring token for mobile and desktop clients.
    It expires every 24hrs requiring client to supply valid username
    and password for new one to be created.
    '''
    def authenticate_credentials(self, key, request=None):
        models = self.get_model()
        try:
            if Token.objects.filter(key=key).exists():
                token = Token.objects.filter(key=key).first()
                # token = models.objects.select_related('user').get(key=key) # ~~~~ OLD Token ~~~~
            else:
                raise AuthenticationFailed({'error': 'Invalid or Inactive Token', 'is_authenticated': False})
        except Exception as e:
            raise AuthenticationFailed({'error': 'Invalid or Inactive Token', 'is_authenticated': False})

        if not token.user.is_active:
            raise AuthenticationFailed({'error': 'Invalid user', 'is_authenticated': False})

        return token.user, token
