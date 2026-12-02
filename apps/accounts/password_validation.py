from django.core.exceptions import ValidationError


class PasswordCharacterValidator:
    """Require an uppercase letter, a digit and a symbol."""

    def validate(self, password, user=None):
        errors = []
        if not any(character.isupper() for character in password):
            errors.append("A senha deve conter pelo menos uma letra maiúscula.")
        if not any(character.isdigit() for character in password):
            errors.append("A senha deve conter pelo menos um número.")
        if not any(not character.isalnum() and not character.isspace() for character in password):
            errors.append("A senha deve conter pelo menos um símbolo.")
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return "A senha deve conter pelo menos uma letra maiúscula, um número e um símbolo."
