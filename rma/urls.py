from django.urls import path
from .views import RmaFileUpload, RmaFileDelete

# from .views import RmaListAPIView, RmaSearchAPIView, RmaAddAPIView, \
#     RmaCloseMarkAPIView, RmaStatusSaveAPIView, DetailsOnPageLoadAPIView, RmaFilterListView, \
#     RmaAddView, OrderCheckView, create_new_rma, EditRmaView, ResolveCloseView, RmaSettingsView, DeleteRmaImageView, \
#     RmaGetByIdApiView, RmaGetByOrderNumberApiView, EditRmaApiView, RmaSearchFilterAPIView, RmaAddNewView, \
#     RmaSettingsAPIView, OrderIdListApiView, RMASingleImageDelete, RMAReportsApiew, \
#     RmaProcessingHrCalculation, RmaFileUpload, RmaFileDelete, SaveRmaCommentAPIView, UpdateRmaComment, \
#     EditRmaCommentAPIView, SaveRmaProductDetailComments, EditRmaManufactureApiView, AddOrderlineToRma, \
#     RefundAmountReportAPIView, RmaReturnReasonReportApiView, RmaReturnReasonByUserReportApiView, \
#     RmaOutcomeReportApiView, ItemReportModAPIView, RefundReportModAPIView, \
#     RmaReasonItemReportBySkuAPIView, RmaStatusTrendReportApiView, RmaLeaderBoardApiView, RmaMappingFilterAPIView, \
#     RmaMappingAPIView, \
#     RmaListTrendAPIView, ResolutionNumberReportApiView

app_name = 'rma'

urlpatterns = [
    path(r'file-upload-api/', RmaFileUpload.as_view(), name='rma-fileupload-api'),
    path(r'file-delete-api/', RmaFileDelete.as_view(), name='rma-delete-api'),
]
