from django.urls import path, register_converter
from django.urls.converters import UUIDConverter
from . import views


class CertificateUUIDConverter(UUIDConverter):
    regex = UUIDConverter.regex.replace('a-f', 'a-fA-F')


register_converter(CertificateUUIDConverter, 'certificate_uuid')

urlpatterns = [
    path('', views.certificate_list, name='certificate_list'),
    path('<certificate_uuid:certificate_id>/download/', views.certificate_pdf, name='certificate_pdf'),
    path('verify/<certificate_uuid:certificate_id>/', views.certificate_verify, name='certificate_verify'),
]
