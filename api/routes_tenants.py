"""
Tenant management routes:
- GET /tenants - Get all tenants (hospitals)
- GET /tenants/{tenant_id} - Get specific tenant details
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
import psycopg
from psycopg.rows import dict_row

from api.schemas import TenantInfo
from api.routes_users import get_db_connection

router = APIRouter()


@router.get("", response_model=List[TenantInfo])
async def get_all_tenants(
    status_filter: Optional[str] = None,
    conn=Depends(get_db_connection),
):
    """
    Get all tenants (hospitals) in the system.

    Optional query parameter:
    - status: Filter by status ('active' or 'inactive')

    Returns list of tenants with their tenant_id and display_name.
    """
    try:
        with conn.cursor() as cur:
            if status_filter:
                # Validate status value
                if status_filter not in ('active', 'inactive'):
                    raise HTTPException(
                        status_code=400,
                        detail="Status must be 'active' or 'inactive'",
                    )

                cur.execute(
                    """
                    SELECT tenant_id, display_name, status, region, created_at
                    FROM tenants
                    WHERE status = %s
                    ORDER BY display_name NULLS LAST, tenant_id
                    """,
                    (status_filter,),
                )
            else:
                cur.execute(
                    """
                    SELECT tenant_id, display_name, status, region, created_at
                    FROM tenants
                    ORDER BY display_name NULLS LAST, tenant_id
                    """
                )

            records = cur.fetchall()

        return [
            TenantInfo(
                tenant_id=record["tenant_id"],
                display_name=record["display_name"],
                status=record["status"],
                region=record["region"],
                created_at=record["created_at"].isoformat() if record["created_at"] else None,
            )
            for record in records
        ]

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve tenants: {str(e)}",
        )


@router.get("/{tenant_id}", response_model=TenantInfo)
async def get_tenant_by_id(
    tenant_id: str,
    conn=Depends(get_db_connection),
):
    """
    Get details for a specific tenant by tenant_id.

    Returns tenant information including tenant_id and display_name.
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT tenant_id, display_name, status, region, created_at
                FROM tenants
                WHERE tenant_id = %s
                """,
                (tenant_id,),
            )
            record = cur.fetchone()

        if not record:
            raise HTTPException(
                status_code=404,
                detail=f"Tenant '{tenant_id}' not found",
            )

        return TenantInfo(
            tenant_id=record["tenant_id"],
            display_name=record["display_name"],
            status=record["status"],
            region=record["region"],
            created_at=record["created_at"].isoformat() if record["created_at"] else None,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve tenant: {str(e)}",
        )
