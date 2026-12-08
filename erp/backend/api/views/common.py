from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from core.models import Company


def company_from(request):
    return get_object_or_404(Company, pk=request.data.get("company") or request.query_params.get("company"))


def statement_response(data):
    amounts = ("debit", "credit", "balance")
    return Response(
        {
            "opening": f"{data['opening']:.2f}",
            "closing": f"{data['closing']:.2f}",
            "rows": [
                {**row, **{key: f"{row[key]:.2f}" for key in amounts}, "date": row["date"].isoformat()}
                for row in data["rows"]
            ],
        }
    )
