from django import forms

class CustomLoginForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Username',
            'autocomplete': 'username',
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Password',
            'autocomplete': 'current-password',
        })
    )
    login_as = forms.ChoiceField(
        choices=[('superuser', 'Superuser'), ('staff', 'Staff')],
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
        label='Login as',
        initial='staff',
    )
