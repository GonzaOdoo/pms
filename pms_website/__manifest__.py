# Copyright (c) 2021 Gray Matter Logic
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": "PMS - Website",
    "summary": "Publish properties on the website",
    "version": "20.0.1.0.0",
    "development_status": "Beta",
    "category": "Generic Modules/Property Management System",
    "website": "https://github.com/OCA/pms",
    "author": "Gray Matter Logic, Odoo Community Association (OCA)",
    "license": "AGPL-3",
    "depends": ["pms_base", "website"],
    "demo": [
        "demo/pms_website_category.xml",
        "demo/pms_amenity.xml",
        "demo/pms_property.xml",
    ],
    "data": [
        "security/ir.access.csv",
        "data/rule.xml",
        "views/website_header.xml",
        "views/website_layout.xml",
        "views/homepage_destinations.xml",
        "views/homepage_values.xml",
        "views/homepage.xml",
        "views/website_menu.xml",
        "views/property_detail_header.xml",
        "views/pms_property_template.xml",
        "views/pms_property.xml",
        "views/pms_amenity_views.xml",
        "views/pms_website_category_views.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "pms_website/static/src/scss/amu_website.scss",
            "pms_website/static/src/scss/amu_property_detail.scss",
            "pms_website/static/src/scss/amu_website_header.scss",
            "pms_website/static/src/scss/amu_website_homepage.scss",
            "pms_website/static/src/scss/amu_website_destinations.scss",
            "pms_website/static/src/scss/amu_website_values.scss",
            "pms_website/static/src/js/property_gallery.js",
        ],
    },
}
