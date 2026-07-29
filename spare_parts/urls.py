# from django.conf.urls import url
from django.urls import path, re_path
from .views import CreateSpareTemplateAPIView, CreateSparePartAPIView, CreateSpareContainerAPIView, SkuContainerEditView, \
    LogBarcodePrintAPIView, SpareContainerEditApiView, NewPartControllerFilterView, \
    SkuTemplateEditView, SkuTemplatePartEditView, SparePartTemplateDeleteAPIView, SparePartsImageDeleteApiView, \
    SparePartsImageUpload, UpdateCommentsSpareContainer, SaveCommentHistoryOnEditApiView, SpareContainerCommentHistorySaveApiView, \
    UpdateTemplateNameApiView, ReplaceSparePartAPIView, \
    PartControllerListView, PartControllerListApiView, RmaPartsListAPIView, CreateSparePartSkuAPIView, SpareTemplateDelete, ShowPartsSkuTemplateView, \
    container_form, PartControllerConstantdataFetchView, TemplateListTemplateController, \
    SpareTemplatePartsListAPIView, AddSparePartAPIView, ExistingSparePartAPIView, SkuTemplateInstruction, \
    UpdateSparePartQuantityApiView, UpdateSpareContainerPartQuantityApiView, \
    TemplatesAPIView, TemplateDetailAPIView, TemplatePartsAPIView, TemplatePartDetailAPIView, \
    ContainersAPIView, ContainerDetailAPIView, ContainerPartsAPIView, ContainerPartDetailAPIView, \
    SparePartsAPIView, SparePartDetailAPIView, ProductsAPIView, ProductDetailAPIView, \
    RmaAPIView, RmaDetailAPIView, TemplateAvailablePartsAPIView, \
    ContainerCommentsAPIView, ContainerCommentDetailAPIView

from django.views.generic import TemplateView

urlpatterns = [

    path('containers-list/', PartControllerListView.as_view(), name='spare_parts_list'),
    path('container-form/', container_form, name='container_form'),

    #~~~~~~~~~~~~~~~~~~~~~SpareContainer controller~~~~~~~~~~~~~~~~~~~~~~~~~~~
    re_path(r'^part-controller-list/$', PartControllerListApiView.as_view(), name='part-controller-list'),
    re_path(r'^create-spare-container-api/$', CreateSpareContainerAPIView.as_view(), name='create-spare-container-api'),
    re_path(r'^spare-part-container-edit-api/(?P<id>\d+)/', SkuContainerEditView.as_view(), name='sku-container-edit-api'),
    re_path(r'^spare-container-edit-api/', SpareContainerEditApiView.as_view(), name='edit_spare_container'),

    re_path(r'^part-controller-filter/$', NewPartControllerFilterView.as_view(), name='part-controller-filter'),
    # Spare container comment Update
    re_path(r'^update-spare-container-comments/', UpdateCommentsSpareContainer.as_view(), name='spare_part_comments'),

    re_path(r'^spare-container-comment-save-api/', SpareContainerCommentHistorySaveApiView.as_view(),
        name='new_spare_container_comments'),

    # Save History Comnts on Edit
    re_path(r'^update-spare-container-history-comments/$', SaveCommentHistoryOnEditApiView.as_view(),
        name='save-history-comments-on-edit'),

    #~~~~~~~~~~~~~~~~~~~~~SparepartTemplate~~~~~~~~~~~~~~~~~~~~~~~~~~~
    # New API for template controller:::
    re_path(r'^spare-parts-list-api/$', TemplateListTemplateController.as_view(), name='spare-parts-list-api/'),
    re_path(r'^create-spare-template-api/$', CreateSpareTemplateAPIView.as_view(), name='create-spare-template-api'),
    re_path(r'^create-spare-part-api/$', CreateSparePartAPIView.as_view(), name='create-spare-part-api'),
    re_path(r'^spare-template-list-api/(?P<id>\d+)/$', SpareTemplatePartsListAPIView.as_view(), name='spare-template-list-api/'),
    re_path(r'^add-spare-part-api/$', AddSparePartAPIView.as_view(), name='add-spare-part-api'),
    re_path(r'^existing-spare-part-api/$', ExistingSparePartAPIView.as_view(), name='existing-spare-part-api'),
    re_path(r'^rma-part-list-api/$', RmaPartsListAPIView.as_view(), name='rma-part-list-api'),

    # create sku spare part
    path('create-spare-part-sku-api/', CreateSparePartSkuAPIView.as_view(), name='create-spare-part-sku-api'),

    # delete apis
    # url(r'^spare-part-delete/(?P<id>\d+)/', SparePartDelete.as_view(), name='spare-part-delete'),
    # url(r'^spare-container-delete/(?P<id>\d+)/', SpareContainerDelete.as_view(), name='spare-container-delete'),
    path('spare-template-delete/<int:id>/', SpareTemplateDelete.as_view(), name='spare-template-delete'),

    # show parts sku templates
    re_path(r'^spare-parts-sku-template-list-api/(?P<id>\d+)/', ShowPartsSkuTemplateView.as_view(), name='parts-sku-template-list-api'),

    # Spare Template Edit
    re_path(r'^spare-part-template-edit-api/(?P<id>\d+)/', SkuTemplateEditView.as_view(), name='sku-template-edit-api'),
    # Spare Parts Edit
    re_path(r'^spare-part-template-part-edit-api/(?P<id>\d+)/', SkuTemplatePartEditView.as_view(), name='sku-template-part-edit-api'),

    # Spare Parts Images
    re_path(r'^spare-part-image-upload/', SparePartsImageUpload.as_view(), name="spare-part-image-upload"),
    re_path(r'^spare-part-image-delete/', SparePartsImageDeleteApiView.as_view(), name='spare-part-image-delete'),

    path('container-controller-common/', PartControllerConstantdataFetchView.as_view(),name="replace-spare-part"),

    #~~~~~~~~~~~~~~~~~~~~~SparepartTemplateInstruction~~~~~~~~~~~~~~~~~~~~~~~~~~~

    path('spare-part-template-instructions-api/<int:id>/', SkuTemplateInstruction.as_view(), name="spare-part-template-instructions"),

    # ~~~~~~~~~~~~~~~~  UPDATE QUANITY NEW API ~~~~~~~~~~~~~~~~~~~
    path('update-spare-container-part-qty/', UpdateSpareContainerPartQuantityApiView.as_view(),
        name='update-spare-container-part-qty'),
    path('update-spare-part-qty/', UpdateSparePartQuantityApiView.as_view(), name='update-spare-part-qty'),
    # path(r'^stock-refresh-api/', StockRefreshApiView.as_view(), name='stock-refresh-api'),

    # Update Template Name
    re_path(r'^update-template-name/', UpdateTemplateNameApiView.as_view(), name='update-template-name'),

    # ~~~~~~~~~~~~~~~~~~~~~SparepartSetting~~~~~~~~~~~~~~~~~~~~~~~~~~~

    re_path(r'^log-barcode-printclick-api/$', LogBarcodePrintAPIView.as_view(), name="log-barcode-printclick-api"),
    path('template-sparepart-delete-api/', SparePartTemplateDeleteAPIView.as_view(),name="template-sparepart-delete"),
    path('replace-spare-part-api/', ReplaceSparePartAPIView.as_view(),name="replace-spare-part"),

    # ~~~~~~~~~~~~~~~~~~~~~RESTful API Structure~~~~~~~~~~~~~~~~~~~~~~~~~~~
    re_path(r'^templates/?$', TemplatesAPIView.as_view(), name='templates'),
    re_path(r'^templates/(?P<id>\d+)/?$', TemplateDetailAPIView.as_view(), name='template-detail'),
    re_path(r'^templates/(?P<id>\d+)/parts/?$', TemplatePartsAPIView.as_view(), name='template-parts'),
    re_path(r'^templates/(?P<id>\d+)/available-parts/?$', TemplateAvailablePartsAPIView.as_view(), name='template-available-parts'),
    re_path(r'^templates/(?P<id>\d+)/parts/(?P<part_id>\d+)/?$', TemplatePartDetailAPIView.as_view(), name='template-part-detail'),

    re_path(r'^containers/?$', ContainersAPIView.as_view(), name='containers'),
    re_path(r'^containers/(?P<id>\d+)/?$', ContainerDetailAPIView.as_view(), name='container-detail'),
    re_path(r'^containers/(?P<id>\d+)/parts/?$', ContainerPartsAPIView.as_view(), name='container-parts'),
    re_path(r'^containers/(?P<id>\d+)/parts/(?P<part_id>\d+)/?$', ContainerPartDetailAPIView.as_view(), name='container-part-detail'),
    re_path(r'^containers/(?P<id>\d+)/comments/?$', ContainerCommentsAPIView.as_view(), name='container-comments'),
    re_path(r'^containers/(?P<id>\d+)/comments/(?P<comment_id>\d+)/?$', ContainerCommentDetailAPIView.as_view(), name='container-comment-detail'),


    re_path(r'^spareparts/?$', SparePartsAPIView.as_view(), name='spareparts'),
    re_path(r'^spareparts/(?P<id>\d+)/?$', SparePartDetailAPIView.as_view(), name='sparepart-detail'),
    
    re_path(r'^products/?$', ProductsAPIView.as_view(), name='products'),
    re_path(r'^products/(?P<sku>[^/]+)/?$', ProductDetailAPIView.as_view(), name='product-detail'),

    re_path(r'^rma/?$', RmaAPIView.as_view(), name='rma'),
    re_path(r'^rma/(?P<id>\d+)/?$', RmaDetailAPIView.as_view(), name='rma-detail'),

]