from django import forms
from django.contrib.auth.forms import AuthenticationForm
from .models import CustomUser, Organization


class OrganizationRegistrationForm(forms.Form):
    # Step 1: Org info
    org_name = forms.CharField(max_length=255, widget=forms.TextInput(attrs={
        'placeholder': 'e.g. Acme Corp', 'class': 'form-input'
    }))
    industry = forms.ChoiceField(choices=[
        ('', 'Select Industry'),
        ('Technology', 'Technology'), ('Finance', 'Finance'),
        ('Healthcare', 'Healthcare'), ('Education', 'Education'),
        ('Retail', 'Retail'), ('Manufacturing', 'Manufacturing'),
        ('Consulting', 'Consulting'), ('Other', 'Other'),
    ], widget=forms.Select(attrs={'class': 'form-input'}))
    org_size = forms.ChoiceField(choices=[
        ('', 'Company Size'),
        ('1-10', '1-10'), ('11-50', '11-50'), ('51-200', '51-200'),
        ('201-500', '201-500'), ('500+', '500+'),
    ], widget=forms.Select(attrs={'class': 'form-input'}))

    # Step 2: Admin user
    first_name = forms.CharField(widget=forms.TextInput(attrs={'placeholder': 'First Name', 'class': 'form-input'}))
    last_name = forms.CharField(widget=forms.TextInput(attrs={'placeholder': 'Last Name', 'class': 'form-input'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'placeholder': 'Work Email', 'class': 'form-input'}))
    password1 = forms.CharField(widget=forms.PasswordInput(attrs={'placeholder': 'Password', 'class': 'form-input'}))
    password2 = forms.CharField(widget=forms.PasswordInput(attrs={'placeholder': 'Confirm Password', 'class': 'form-input'}))

    def clean_email(self):
        email = self.cleaned_data['email']
        if CustomUser.objects.filter(email=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('password1'), cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Passwords do not match.')
        return cleaned


class CustomLoginForm(AuthenticationForm):
    username = forms.CharField(widget=forms.TextInput(attrs={
        'placeholder': 'Work Email or Username', 'class': 'form-input', 'autofocus': True
    }))
    password = forms.CharField(widget=forms.PasswordInput(attrs={
        'placeholder': 'Password', 'class': 'form-input'
    }))


class InviteEmployeeForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['first_name', 'last_name', 'email', 'role']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-input'}),
            'last_name': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'role': forms.Select(attrs={'class': 'form-input'}),
        }

class EditEmployeeForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['first_name', 'last_name', 'role', 'is_active']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-input'}),
            'last_name': forms.TextInput(attrs={'class': 'form-input'}),
            'role': forms.Select(attrs={'class': 'form-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }
