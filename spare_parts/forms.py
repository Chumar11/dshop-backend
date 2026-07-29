from django import forms
from .models import SpareParts, SpareTemplates, SpareContainer, SparePartSettings, STATUS, WAREHOUSE
from rma.models import NewRma
import pdb

class ContainerForm(forms.ModelForm):
    container_name = forms.CharField(max_length=100, required=True, label="Container Name *")
    part_number = forms.CharField(max_length=100, required=False, label="Part Number")
    sku_template = forms.ModelChoiceField(
        queryset=SpareTemplates.objects.all().order_by('-id'),
        empty_label="Select SKU Template",
        required=True,
        label="SKU Template"
    )
    status = forms.ModelChoiceField(
        queryset=SparePartSettings.objects.all(),
        empty_label="Select Status",
        required=True,
        label="Status"
    )
    warehouse = forms.ModelChoiceField(
        queryset=SparePartSettings.objects.all(),
        empty_label="Select Warehouse",
        required=True,
        label="Warehouse"
    )
    comments = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 4}),
        required=False,
        label="Comments"
    )
    location = forms.CharField(max_length=100, required=False, label="Location")
    rma_number = forms.ModelChoiceField(
        queryset=NewRma.objects.all().order_by('date_issued').exclude(rma_status="Closed")[:1000],
        empty_label="Select RMA",
        required=False,
        label="RMA Number"
    )
    spare_container_flag = forms.BooleanField(
        required=False,
        label="Add new container as Parts Only?",
        initial=False
    )

    # part = forms.ModelChoiceField(queryset=SpareParts.objects.all(), empty_label="Select a Spare Part", required=True)

    class Meta:
        model = SpareContainer
        fields = ['container_name', 'part_number', 'sku_template', 'status', 'warehouse', 'comments', 'location']
        widgets = {
            'status': forms.Select(choices=STATUS),
            'warehouse': forms.Select(choices=WAREHOUSE),
            'comments': forms.Textarea(attrs={'rows': 4}),
        }