"""
Provenance DAG builder. Every DatasetVersion gets a root node
(`version`), leaf SOURCE nodes, and derived TRANSFORM/ANONYMIZE nodes
whose parents point at their inputs.

The final manifest includes a canonical hash of the DAG so two builds
with identical inputs can be verified as identical.
"""
import hashlib
import json
import logging

from django.db import transaction
from django.utils import timezone

from .models import ProvenanceNode, DatasetVersion

logger = logging.getLogger(__name__)


def _canonical(obj):
    """Stable JSON for hashing."""
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)


@transaction.atomic
def attach_source(version, source_type, *, rows, sha256, spec=None, label=None):
    """
    Add a SOURCE leaf node to a version.
    """
    node = ProvenanceNode.objects.create(
        version=version,
        node_type=ProvenanceNode.NodeType.SOURCE,
        label=label or f'source:{source_type}',
        spec={
            'source_type': source_type,
            'rows': int(rows),
            'sha256': sha256,
            **(spec or {}),
        },
    )
    return node


@transaction.atomic
def attach_transform(version, *, node_type, label, parents, spec=None):
    """
    Add a derived node (FILTER, TRANSFORM, MERGE, ANONYMIZE) linking to parents.
    """
    assert node_type in ProvenanceNode.NodeType.values
    node = ProvenanceNode.objects.create(
        version=version,
        node_type=node_type,
        label=label,
        spec=spec or {},
    )
    if parents:
        node.parents.set(parents)
    return node


def compute_manifest(version, *, sources_summary, filters, consent_check,
                     anonymization, totals):
    """
    Build the manifest dict AND embed a canonical hash over the DAG.
    Returns (manifest, dag_hash).
    """
    nodes = list(
        version.provenance_nodes.values(
            'id', 'node_type', 'label', 'spec',
        ).order_by('created_at')
    )
    # parents snapshot
    edges = []
    for n in version.provenance_nodes.prefetch_related('parents'):
        for p in n.parents.all():
            edges.append([str(n.id), str(p.id)])
    edges.sort()

    dag = {'nodes': nodes, 'edges': edges}
    dag_hash = hashlib.sha256(_canonical(dag).encode('utf-8')).hexdigest()

    manifest = {
        'sources': sources_summary,
        'filters': filters,
        'consent_check': consent_check,
        'anonymization': anonymization,
        'totals': totals,
        'provenance': {
            'dag_hash': dag_hash,
            'node_count': len(nodes),
            'edge_count': len(edges),
        },
        'built_at': timezone.now().isoformat(),
    }
    return manifest, dag_hash


def verify(version, expected_dag_hash):
    """
    Recompute DAG hash and compare. Raises ValueError on mismatch.
    Used by exports before serving files to partners.
    """
    _, actual = compute_manifest(
        version,
        sources_summary=version.manifest.get('sources', {}),
        filters=version.manifest.get('filters', {}),
        consent_check=version.manifest.get('consent_check', {}),
        anonymization=version.manifest.get('anonymization', 'NONE'),
        totals=version.manifest.get('totals', {}),
    )
    if actual != expected_dag_hash:
        raise ValueError(
            f'provenance mismatch: expected {expected_dag_hash} got {actual}'
        )
    return True