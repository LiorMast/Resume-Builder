"""Test utility: a minimal profile with the shape factsheet()/compute_status() expect."""


def mini_profile():
    return {
        "work": [{"id": "dell", "name": "Dell Technologies", "position": "Technical Support Specialist", "startDate": "2019",
                  "endDate": "2020", "aliases": [], "facts": [
                      {"id": "dell.docs", "text": "Documented known issues.", "status": "verified"},
                      {"id": "dell.sap", "text": "Worked with SAP.", "status": "unconfirmed"}]}],
        "military": [], "education": [], "certificates": [], "projects": [],
        "skillInventory": [{"name": "Documentation", "category": "Duties & Domains", "tier": "evidenced", "evidence": ["dell.docs"]},
                           {"name": "Kubernetes", "category": "DevOps", "tier": "listed", "evidence": []},
                           {"name": "Linux", "category": "Systems & Networking", "tier": "evidenced", "evidence": ["x"]},
                           {"name": "Terraform", "category": "DevOps", "tier": "rejected", "evidence": []}],
        "languages": [{"language": "Hebrew", "fluency": "Native"}],
    }
