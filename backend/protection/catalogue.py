"""
Part B -- the biological product catalogue.

Every entry below was taken from an extension source that was actually
read, and the dose/timing text follows that source's wording. Nothing here
is written from memory. Diseases with no biological option in these sources
(black pepper pollu disease, rice tungro, arecanut yellow leaf disease and
foot rot, both cocoa diseases) deliberately have no entry -- the app then
shows the disease's existing treatment advice instead.

Before this goes in front of real farmers, the entries should be reviewed
by the project guide or an agricultural expert (see the design doc).
"""

TSS_PEPPER = (
    "TSS Sirsi (The Totgars' Co-operative Sale Society), Black pepper - plant protection (foot rot disease)",
    "https://tssindia.in/others/about-pepper/plant-protection",
)
TNAU_PEPPER = (
    "TNAU Agritech Portal, Black pepper - natural farming (diseases)",
    "https://agritech.tnau.ac.in/horticulture/horti_spice%20crops_pepper_naturalfarming.html",
)
KAU_PEPPER = (
    "Kerala Agricultural University (CELKAU), Black pepper - diseases in the main field",
    "https://celkau.in/Crops/Spices/Pepper/diseases_mainfield.aspx",
)
TNAU_BIOCONTROL = (
    "TNAU Agritech Portal, Crop protection - biocontrol agents (Bacillus subtilis)",
    "https://agritech.tnau.ac.in/crop_protection/crop_prot_biocontrol%20control_agents.html",
)
TNAU_RICE_ORGANIC = (
    "TNAU Agritech Portal, Organic package of practices for rice - disease management",
    "https://agritech.tnau.ac.in/agriculture/agri_organic%20Dieases%20mgmt.html",
)
UAHS_ARECANUT = (
    "Naik et al. (2019), Management of fruit rot disease of arecanut caused by Phytophthora meadii, "
    "Int. J. Curr. Microbiol. App. Sci. 8(4): 837-847 (UAHS Shivamogga with ICAR-CPCRI)",
    "https://krishi.icar.gov.in/jspui/bitstream/123456789/81840/1/management%20of%20fruit%20rot.pdf",
)

BACILLUS_CAUTION = (
    "Talc-based product: do not mix with fungicides, and use within four months of manufacture "
    "(TNAU). Compatible with biofertilisers."
)

PRODUCTS = [
    {
        "name": "Trichoderma basin application (pepper foot rot)",
        "agent": "Trichoderma harzianum",
        "product_type": "fungal_biocontrol",
        "crop": "Black Pepper",
        "diseases": ["Phytophthora Foot Rot (Quick Wilt)"],
        "stages": [],
        "method": "soil_application",
        "dose": "50 g per vine, applied around the base of the vine (for a product with about 10^10 cfu/g, as the source states).",
        "timing": "At the onset of monsoon (May-June), and again in August-September.",
        "months": "5,6,8,9",
        "cautions": (
            "The source pairs this with a foliar spray of potassium phosphonate 0.3% or Bordeaux mixture 1% "
            "at the same times. Kerala Agricultural University advises only chemical control in fields "
            "already badly affected by Phytophthora."
        ),
        "source": TSS_PEPPER,
    },
    {
        "name": "Trichoderma + Pseudomonas mixture (pepper foot rot)",
        "agent": "Trichoderma and Pseudomonas fluorescens",
        "product_type": "microbial_consortium",
        "crop": "Black Pepper",
        "diseases": ["Phytophthora Foot Rot (Quick Wilt)"],
        "stages": [],
        "method": "soil_application",
        "dose": "50 g of the Trichoderma-Pseudomonas mixture per vine per year.",
        "timing": "No timing stated by this source; Kerala Agricultural University advises inoculating vines at planting and in the pre-monsoon period.",
        "months": "",
        "cautions": "",
        "source": TNAU_PEPPER,
    },
    {
        "name": "Lime and neem cake (pepper foot rot)",
        "agent": "Neem cake with lime",
        "product_type": "organic_amendment",
        "crop": "Black Pepper",
        "diseases": ["Phytophthora Foot Rot (Quick Wilt)"],
        "stages": [],
        "method": "soil_application",
        "dose": "1 kg lime and 2 kg neem cake per standard (support tree) per year; apply the neem cake four weeks after the lime.",
        "timing": "Pre-monsoon dose (April-May).",
        "months": "4,5",
        "cautions": "Part of field sanitation; not a cure on its own.",
        "source": KAU_PEPPER,
    },
    {
        "name": "Pochonia chlamydosporia (pepper slow decline)",
        "agent": "Pochonia chlamydosporia",
        "product_type": "fungal_biocontrol",
        "crop": "Black Pepper",
        "diseases": ["Slow Decline (Slow Wilt)"],
        "stages": [],
        "method": "soil_application",
        "dose": "50 g per vine.",
        "timing": "Twice a year: April-May and September-October.",
        "months": "4,5,9,10",
        "cautions": "Slow decline is caused by nematodes with fungi; use nematode-free rooted cuttings when replanting.",
        "source": KAU_PEPPER,
    },
    {
        "name": "Trichoderma harzianum (pepper slow decline)",
        "agent": "Trichoderma harzianum",
        "product_type": "fungal_biocontrol",
        "crop": "Black Pepper",
        "diseases": ["Slow Decline (Slow Wilt)"],
        "stages": [],
        "method": "soil_application",
        "dose": "50 g per vine.",
        "timing": "Twice a year: April-May and September-October.",
        "months": "4,5,9,10",
        "cautions": "Slow decline is caused by nematodes with fungi; use nematode-free rooted cuttings when replanting.",
        "source": KAU_PEPPER,
    },
    {
        "name": "Bacillus subtilis seed treatment (rice)",
        "agent": "Bacillus subtilis (talc formulation)",
        "product_type": "bacterial_biocontrol",
        "crop": "Rice",
        "diseases": ["Blast", "Brown Spot"],
        "stages": ["Germination"],
        "method": "seed_treatment",
        "dose": "10 g per kg of seed (dry seed treatment).",
        "timing": "Before sowing.",
        "months": "",
        "cautions": BACILLUS_CAUTION,
        "source": TNAU_RICE_ORGANIC,
    },
    {
        "name": "Bacillus subtilis seedling root dip (rice blast)",
        "agent": "Bacillus subtilis (talc formulation)",
        "product_type": "bacterial_biocontrol",
        "crop": "Rice",
        "diseases": ["Blast"],
        "stages": ["Germination", "Vegetative growth / Tillering"],
        "method": "root_dip",
        "dose": "2.5 kg of the formulation in water stagnated over 25 sq. m; dip the seedling roots for at least 30 minutes (longer soaking works better).",
        "timing": "At transplanting.",
        "months": "",
        "cautions": BACILLUS_CAUTION,
        "source": TNAU_BIOCONTROL,
    },
    {
        "name": "Bacillus subtilis soil application (rice blast)",
        "agent": "Bacillus subtilis (talc formulation)",
        "product_type": "bacterial_biocontrol",
        "crop": "Rice",
        "diseases": ["Blast"],
        "stages": ["Vegetative growth / Tillering"],
        "method": "soil_application",
        "dose": "2.5 kg per hectare mixed with 50 kg of well-decomposed farmyard manure or sand.",
        "timing": "30 days after transplanting.",
        "months": "",
        "cautions": BACILLUS_CAUTION,
        "source": TNAU_BIOCONTROL,
    },
    {
        "name": "Bacillus subtilis foliar spray 0.2% (rice blast)",
        "agent": "Bacillus subtilis (talc formulation)",
        "product_type": "bacterial_biocontrol",
        "crop": "Rice",
        "diseases": ["Blast"],
        "stages": ["Flowering / Panicle stage"],
        "method": "foliar_spray",
        "dose": "0.2% spray (1 kg per hectare).",
        "timing": "From 45 days after transplanting, every 10 days, 3 times; one spray is enough if no disease is seen.",
        "months": "",
        "cautions": BACILLUS_CAUTION,
        "source": TNAU_BIOCONTROL,
    },
    {
        "name": "Bacillus subtilis foliar spray 0.5% (rice brown spot)",
        "agent": "Bacillus subtilis (talc formulation)",
        "product_type": "bacterial_biocontrol",
        "crop": "Rice",
        "diseases": ["Brown Spot"],
        "stages": ["Flowering / Panicle stage"],
        "method": "foliar_spray",
        "dose": "0.5% spray.",
        "timing": "At 45, 55 and 65 days after transplanting.",
        "months": "",
        "cautions": "TNAU's biocontrol page gives 0.2% for blast; follow the product label. " + BACILLUS_CAUTION,
        "source": TNAU_RICE_ORGANIC,
    },
    {
        "name": "Neem oil 3% or NSKE 5% spray (rice bacterial leaf blight)",
        "agent": "Neem oil / neem seed kernel extract",
        "product_type": "botanical",
        "crop": "Rice",
        "diseases": ["Bacterial Leaf Blight"],
        "stages": [],
        "method": "foliar_spray",
        "dose": "Neem oil 3% or neem seed kernel extract (NSKE) 5% spray.",
        "timing": "No timing stated by the source.",
        "months": "",
        "cautions": "Use disease-free seed.",
        "source": TNAU_RICE_ORGANIC,
    },
    {
        "name": "Fresh cow dung extract 20% spray (rice bacterial leaf blight)",
        "agent": "Fresh cow dung extract",
        "product_type": "organic_amendment",
        "crop": "Rice",
        "diseases": ["Bacterial Leaf Blight"],
        "stages": [],
        "method": "foliar_spray",
        "dose": "20% fresh cow dung extract.",
        "timing": "Spray twice at a 15-day interval, starting when the disease first appears.",
        "months": "",
        "cautions": "",
        "source": TNAU_RICE_ORGANIC,
    },
    {
        "name": "Microbial consortium (arecanut fruit rot / koleroga)",
        "agent": "Trichoderma harzianum, Pseudomonas fluorescens and Bacillus",
        "product_type": "microbial_consortium",
        "crop": "Arecanut",
        "diseases": ["Mahali / Koleroga (Bud Rot)"],
        "stages": [],
        "method": "foliar_spray",
        "dose": (
            "Spray 20 ml each of Trichoderma harzianum, Pseudomonas fluorescens and Bacillus per palm, plus a soil "
            "application of the consortium at 100 g per plant with 1 kg of farmyard manure or compost per year."
        ),
        "timing": "First spray on 15-25 April, then every 30 days.",
        "months": "4",
        "cautions": (
            "In this 3-year field trial, 1% Bordeaux mixture controlled fruit rot best and cost far less "
            "(Rs 4,500/ha against Rs 23,750/ha for the consortium). Treat the consortium as a biological "
            "alternative, not a replacement for the standard Bordeaux spray."
        ),
        "source": UAHS_ARECANUT,
    },
]


def seed_bio_products(stdout=None):
    """
    Create or update every catalogue entry (idempotent, keyed by name).
    Skips an entry whose crop or diseases are not in the database yet.
    """
    from crops.models import Crop, CropStage, Disease
    from .models import BioProduct

    created = updated = 0
    for entry in PRODUCTS:
        crop = Crop.objects.filter(name=entry["crop"]).first()
        if crop is None:
            continue
        diseases = list(Disease.objects.filter(crop=crop, name__in=entry["diseases"]))
        if len(diseases) != len(entry["diseases"]):
            continue
        title, url = entry["source"]
        fields = {k: entry[k] for k in ("agent", "product_type", "method", "dose", "timing", "months", "cautions")}
        product, was_created = BioProduct.objects.update_or_create(
            name=entry["name"], defaults={**fields, "crop": crop, "source_title": title, "source_url": url},
        )
        product.diseases.set(diseases)
        product.stages.set(CropStage.objects.filter(crop=crop, name__in=entry["stages"]))
        created += was_created
        updated += not was_created
    if stdout is not None:
        stdout.write(f"Biological products: {created} created, {updated} updated.")
    return created, updated
