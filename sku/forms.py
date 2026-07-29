from dal import autocomplete
from django import forms

from dashboard.models import Products
from dal_select2.widgets import Select2Multiple
import dal_select2
from crispy_forms.helper import FormHelper

from sku.models import SkuParts, SkuContainer


class CreateSkuForm(forms.Form):
    sku_template_name = forms.CharField(max_length=50, label="Template Name*", required=False)
    product = forms.ChoiceField(required=False, label="Product Name*")
    part = forms.MultipleChoiceField(widget=dal_select2.widgets.Select2Multiple(url=None, attrs={'id': 'parts'}),
                                     label='Parts',
                                     required=False)

    container = forms.MultipleChoiceField(
        widget=dal_select2.widgets.Select2Multiple(url=None, attrs={'id': 'container'}),
        label='Container*',
        required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        iquery = Products.objects.values_list('name', 'sku').distinct()
        skutemplatelist = SkuParts.objects.all()
        choice_list = []
        choice_list_part = []
        for obj in iquery:
            obj = list(obj)
            if obj[0] != None and obj[1] != None:
                obj_tuple = [obj[1], obj[0]]
            else:
                obj[0] = "None" if obj[0] == None else str(obj[0])
                obj[1] = "None" if obj[1] == None else str(obj[1])
                obj_tuple = [obj[1], obj[0]]
            choice_list.append(obj_tuple)
        for sku in skutemplatelist:
            if sku.sku_type == 'SKU_TEMPLATE':
                for choice in choice_list:
                    if sku.product_name.name == choice[1]:
                        print(f'{sku.product_name.name}\n')
                        choice_list.remove(choice)
            else:
                print('No Data in SkuParts')

        choice_list.insert(0, ('', '--'))
        self.fields['product'].choices = tuple(choice_list)

        partlist = SkuParts.objects.filter(sku_type="SKU_PART").values_list('part_name', 'sku').distinct()
        for part in partlist:
            part = list(part)
            if part[0] != None and part[1] != None:
                obj_tuple = [part[1], part[0]]
            else:
                part[0] = "None" if part[0] == None else str(part[0])
                part[1] = "None" if part[1] == None else str(part[1])
                obj_tuple = [part[1], part[0]]
            choice_list_part.append(obj_tuple)
        self.fields['part'].choices = tuple(choice_list_part)

        contanier_list = []
        containers = SkuContainer.objects.all()
        for container in containers:
            container_tuple = [container.id, container.container_name]
            contanier_list.append(container_tuple)
        self.fields['container'].choices = contanier_list

        if args and args[0].get('all') != None:
            if args[0].get('all')[0] == 'all':
                self.fields['sku_name'].required = False
        self.helper = FormHelper()


class SkuFilterForm(forms.Form):
    sku_type = forms.ChoiceField(required=False, label="Select SKU Type")
    date_type = forms.ChoiceField(required=False, label="Date Type")
    staff_username = forms.ChoiceField(required=False, label='Staff User', disabled=True)
    rma_number = forms.CharField(max_length=50, required=False, label="RMA Number")
    sku = forms.CharField(max_length=200, required=False, label='SKU', disabled=True)
    start_date = forms.DateField(required=False, label="Start Date",
                                 widget=forms.DateInput(attrs={'type': 'date', 'name': 'start_date', 'id': 'start_date',
                                                               'disabled': 'true'}))
    end_date = forms.DateField(required=False, label="End Date",
                               widget=forms.DateInput(
                                   attrs={'type': 'date', 'name': 'end_date', 'id': 'end_date', 'disabled': 'true'}))
    sku_type = forms.ChoiceField(required=False, label="Select SKU Type")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choice_list = [
            ('-', ''),
            ('sku_template', 'SKU Template'),
            ('sku_container', 'SKU Container'),
            ('sku_parts', 'SKU Parts')
        ]
        self.fields['sku_type'].choices = tuple(choice_list)
        datetime_choices = (
            ('', '-'),
            ('date_created', 'Created'),
            # ('date_updated', 'Updated'),
            # ('date_approved', 'Completed')
        )
        self.fields['date_type'].choices = datetime_choices
        staff_user_choices = (
            ('', '-'),
            ('Creator', 'Open'),
            ('Updater', 'Updater'),
            ('Closer', 'Closer'),
            ('Support', 'Support'),
            ('Reception', 'Reception'),

        )
        self.fields['staff_username'].choices = staff_user_choices
        sku_type_choices = [
            ('', '--'),
            ('sku_template', 'SKU Template'),
            ('sku_container', 'SKU Container'),
            ('sku_part', 'SKU Part')
        ]
        self.fields['sku_type'].choices = sku_type_choices


class CreatePartForm(forms.Form):
    part_name = forms.CharField(max_length=50, required=False, label='Part Name*')
    price = forms.FloatField(required=False, label='Price*', max_value=1000000000)
    part_images = forms.ImageField(required=False, label='Upload Image*')
    comments = forms.CharField(label="Comments*", widget=forms.Textarea(attrs={'rows': 4, 'cols': 15}), required=False)
    # container = forms.MultipleChoiceField(
    #     widget=dal_select2.widgets.Select2Multiple(url=None, attrs={'id': 'container'}),
    #     label='Containers',
    #     required=False)
    container = forms.ChoiceField(required=False, label="Container")
    part = forms.MultipleChoiceField(
        widget=dal_select2.widgets.Select2Multiple(url=None, attrs={'id': 'part'}),
        label='Parts',
        required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        contanier_list = []
        part_list = []
        containers = SkuContainer.objects.all()
        parts = SkuParts.objects.filter(sku_type="SKU_PART")

        for container in containers:
            container_tuple = [container.id, container.container_name]
            contanier_list.append(container_tuple)
        contanier_list[0] = ('', '--')
        self.fields['container'].choices = contanier_list

        for part in parts:
            part_tuple = [part.id, part.part_name]
            part_list.append(part_tuple)
        self.fields['part'].choices = part_list
        if args and args[0].get('all') != None:
            if args[0].get('all')[0] == 'all':
                self.fields['product'].required = False
        self.helper = FormHelper()


class CreateSkuContainer(forms.Form):
    container_name = forms.CharField(label="Container Name*", required=False, max_length=50)
    product = forms.ChoiceField(required=False, label="Product Name*")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        iquery = Products.objects.values_list('name', 'sku').distinct()
        containers = SkuContainer.objects.all()
        choice_list = []
        for obj in iquery:
            obj = list(obj)
            if obj[0] != None and obj[1] != None:
                obj_tuple = [obj[1], obj[0]]
            else:
                obj[0] = "None" if obj[0] == None else str(obj[0])
                obj[1] = "None" if obj[1] == None else str(obj[1])
                obj_tuple = [obj[1], obj[0]]
            choice_list.append(obj_tuple)

        # removing products which already has containers.------------
        for container in containers:
            for choice in choice_list:
                if container.product.name == choice[1]:
                    choice_list.remove(choice)

        choice_list.insert(0, ('', '--'))
        self.fields['product'].choices = tuple(choice_list)
        if args and args[0].get('all') != None:
            if args[0].get('all')[0] == 'all':
                self.fields['product'].required = False
        self.helper = FormHelper()
