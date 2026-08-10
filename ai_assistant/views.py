from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import CustomTokenAuthentication

from .image_analysis import InvalidPartImage, analyze_part_image
from .inventory import search_inventory
from .ollama import OllamaClient, OllamaServiceError
from .rma_summary import find_rma, summarize_rma


class AuthenticatedAIAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    @staticmethod
    def success(data, message="AI response generated successfully"):
        return Response(
            {"status": True, "message": message, "data": data},
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def error(message, response_status=status.HTTP_400_BAD_REQUEST):
        return Response(
            {"status": False, "message": message, "data": None},
            status=response_status,
        )


class AIHealthAPIView(AuthenticatedAIAPIView):
    def get(self, request):
        try:
            health = OllamaClient().health()
        except OllamaServiceError as exc:
            return self.error(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE)
        response_status = status.HTTP_200_OK if health["model_available"] else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(
            {
                "status": health["model_available"],
                "message": (
                    "Ollama and the configured model are ready."
                    if health["model_available"]
                    else "Ollama is running, but the configured model is not installed."
                ),
                "data": health,
            },
            status=response_status,
        )


class InventorySearchAPIView(AuthenticatedAIAPIView):
    def post(self, request):
        query = str(request.data.get("query", "")).strip()
        if not query:
            return self.error("Search query is required.")
        if len(query) > 500:
            return self.error("Search query must be 500 characters or fewer.")
        try:
            data = search_inventory(query)
        except OllamaServiceError as exc:
            return self.error(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE)
        return self.success(data, "Inventory search completed.")


class RMASummaryAPIView(AuthenticatedAIAPIView):
    def post(self, request):
        identifier = str(request.data.get("rma_id", "")).strip()
        if not identifier:
            return self.error("RMA ID, order ID, or ticket number is required.")
        rma = find_rma(identifier)
        if rma is None:
            return self.error("RMA not found.", status.HTTP_404_NOT_FOUND)
        try:
            data = summarize_rma(rma)
        except OllamaServiceError as exc:
            return self.error(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE)
        return self.success(data, "RMA summary generated.")


class PartImageAnalysisAPIView(AuthenticatedAIAPIView):
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        uploaded_file = request.FILES.get("image")
        if uploaded_file is None:
            return self.error("Part image is required.")

        hint = str(request.data.get("hint", "")).strip()[:100]
        user_prompt = str(request.data.get("prompt", "")).strip()[:500]
        part_id_value = str(request.data.get("part_id", "")).strip()
        part_id = int(part_id_value) if part_id_value.isdigit() else None

        try:
            data = analyze_part_image(
                uploaded_file,
                hint=hint,
                part_id=part_id,
                user_prompt=user_prompt,
            )
        except InvalidPartImage as exc:
            return self.error(str(exc))
        except OllamaServiceError as exc:
            return self.error(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE)
        return self.success(data, "Part image analyzed.")
