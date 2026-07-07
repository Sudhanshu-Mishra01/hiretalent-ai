from django import forms
from .models import Job, Application


class JobForm(forms.ModelForm):
    skills_input = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-input',
            'placeholder': 'e.g. Python, Django, REST APIs (comma separated)'
        }),
        help_text='Comma-separated skills'
    )

    class Meta:
        model = Job
        fields = [
            'title', 'department', 'location', 'work_type',
            'experience_required', 'description', 'responsibilities',
            'requirements', 'nice_to_have', 'salary_min', 'salary_max',
            'status', 'application_deadline',
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. Senior Backend Engineer'}),
            'department': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. Engineering'}),
            'location': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. Mumbai, India'}),
            'work_type': forms.Select(attrs={'class': 'form-input'}),
            'experience_required': forms.Select(attrs={'class': 'form-input'}),
            'description': forms.Textarea(attrs={'class': 'form-input', 'rows': 4}),
            'responsibilities': forms.Textarea(attrs={'class': 'form-input', 'rows': 5}),
            'requirements': forms.Textarea(attrs={'class': 'form-input', 'rows': 5}),
            'nice_to_have': forms.Textarea(attrs={'class': 'form-input', 'rows': 3}),
            'salary_min': forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Min (₹ LPA)'}),
            'salary_max': forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Max (₹ LPA)'}),
            'status': forms.Select(attrs={'class': 'form-input'}),
            'application_deadline': forms.DateInput(attrs={'class': 'form-input', 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.skills_required:
            self.fields['skills_input'].initial = ', '.join(self.instance.skills_required)

    def save(self, commit=True):
        instance = super().save(commit=False)
        skills_raw = self.cleaned_data.get('skills_input', '')
        instance.skills_required = [s.strip() for s in skills_raw.split(',') if s.strip()]
        if commit:
            instance.save()
        return instance


class ApplicationUploadForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ['candidate_name', 'candidate_email', 'candidate_phone', 'resume']
        widgets = {
            'candidate_name': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Full Name'}),
            'candidate_email': forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Email'}),
            'candidate_phone': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Phone'}),
            'resume': forms.FileInput(attrs={'class': 'form-input', 'accept': '.pdf,.doc,.docx'}),
        }
