"""Reference taxonomy: academic fields (categories) and a starter skill list. Admins can edit both."""
from django.db import migrations
from django.utils.text import slugify

CATEGORIES = [
    ("Engineering", "gear", "Mechanical, civil, electrical, electronics, chemical and more"),
    ("Computer Science & IT", "cpu", "Software, web, data, cloud, cybersecurity"),
    ("Commerce", "receipt", "Accounting, taxation, auditing, banking operations"),
    ("Finance", "graph-up-arrow", "Investment, equity research, financial analysis"),
    ("Management", "diagram-3", "Operations, strategy, business development"),
    ("Human Resources", "people", "Recruitment, L&D, HR operations"),
    ("Marketing", "megaphone", "Digital, brand, content, social media, sales"),
    ("Pharmacy", "capsule", "Pharma research, QA/QC, regulatory affairs"),
    ("Healthcare", "heart-pulse", "Clinical, hospital administration, public health"),
    ("Law", "bank", "Corporate, litigation, legal research, compliance"),
    ("Science", "radioactive", "Biotech, chemistry, physics, research labs"),
    ("Design", "palette", "UI/UX, graphic, product, fashion design"),
    ("Architecture", "buildings", "Architecture, interior design, urban planning"),
    ("Hospitality", "cup-hot", "Hotel management, travel, tourism, culinary"),
    ("Media & Communication", "camera-reels", "Journalism, PR, content, film"),
    ("Education", "mortarboard", "Teaching, edtech, curriculum design"),
    ("Agriculture", "tree", "Agritech, food processing, agribusiness"),
    ("Other", "grid", "Other professional streams"),
]

SKILLS = [
    "Python", "Java", "JavaScript", "React", "Django", "SQL", "Data Analysis", "Machine Learning", "Excel",
    "Power BI", "Tally", "GST", "Accounting", "Financial Modelling", "Equity Research", "Digital Marketing",
    "SEO", "Content Writing", "Social Media Marketing", "Sales", "Communication", "Recruitment",
    "HR Operations", "Business Development", "Market Research", "Figma", "UI/UX Design", "Adobe Photoshop",
    "Illustrator", "AutoCAD", "SolidWorks", "Revit", "MATLAB", "Embedded Systems", "PLC", "Legal Research",
    "Contract Drafting", "Pharmacovigilance", "Clinical Research", "Lab Techniques", "Customer Service",
    "Event Management", "Hotel Operations", "Video Editing", "Public Speaking", "C++", "Node.js", "AWS",
    "Android", "Cybersecurity", "Operations", "Project Management", "Teaching",
]


def seed(apps, schema_editor):
    Category = apps.get_model("internships", "Category")
    Skill = apps.get_model("internships", "Skill")
    for i, (name, icon, desc) in enumerate(CATEGORIES):
        Category.objects.get_or_create(
            slug=slugify(name), defaults={"name": name, "icon": icon, "description": desc, "order": i}
        )
    for name in SKILLS:
        Skill.objects.get_or_create(slug=slugify(name) or name.lower(), defaults={"name": name})


def unseed(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [("internships", "0002_initial")]
    operations = [migrations.RunPython(seed, unseed)]
