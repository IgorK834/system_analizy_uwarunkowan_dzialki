/**
 * Sekcje drogi i zabudowy sąsiedniej wygenerowane przez backend (`build_road_context`, `build_neighbour_buildings`)
 * na zamrożonej geometrii raportu — po jednym przypadku na istotną sytuację (Task 23.2–23.3); linie energetyczne (#391)
 * powstają z przypadku użycia `find_power_lines` na sztywnym porcie. Nie edytuj ręcznie:
 * `python scripts/export_bdot_fixtures.py > ../frontend/test/bdotFixtures.ts`.
 */
import type { NeighbourBuildingsResult, PowerLinesResult, RoadContextResult } from "@/lib/types";

export const ROAD_CASES: Record<string, RoadContextResult> = {
  "available": {
    "schema_version": "1.1",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": {
      "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
      "distance_m": 12.0,
      "relation": "disjoint",
      "geometry_kind": "carriageway_axis",
      "category": "gminna",
      "road_class": "droga lokalna",
      "road_number": null,
      "street_name": "ul. Przykładowa",
      "surface_material": "masa bitumiczna",
      "surface_width_m": 6.0,
      "position": "na powierzchni gruntu",
      "feature_version": "2026-01-22T00:00:00+00:00",
      "road_geojson": {
        "type": "Feature",
        "geometry": {
          "type": "LineString",
          "coordinates": [
            [
              19.922207275,
              50.059489429
            ],
            [
              19.923394983,
              50.059479986
            ]
          ]
        },
        "properties": {
          "layer": "road_context",
          "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
          "distance_m": 12.0,
          "category": "gminna",
          "road_class": "droga lokalna"
        }
      },
      "link_geojson": {
        "type": "Feature",
        "geometry": {
          "type": "LineString",
          "coordinates": [
            [
              19.922768267,
              50.059592933
            ],
            [
              19.922766196,
              50.059484987
            ]
          ]
        },
        "properties": {
          "layer": "road_context_link",
          "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
          "distance_m": 12.0,
          "category": "gminna",
          "road_class": "droga lokalna"
        }
      }
    },
    "search_radius_m": 25.0,
    "searched_radii_m": [
      25.0
    ],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": true,
    "intersecting_road_count": 0,
    "touching_road_count": 0,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "intersects": {
    "schema_version": "1.1",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": {
      "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
      "distance_m": 0.0,
      "relation": "intersects",
      "geometry_kind": "carriageway_axis",
      "category": "gminna",
      "road_class": "droga lokalna",
      "road_number": null,
      "street_name": "ul. Przykładowa",
      "surface_material": "masa bitumiczna",
      "surface_width_m": 6.0,
      "position": "na powierzchni gruntu",
      "feature_version": "2026-01-22T00:00:00+00:00",
      "road_geojson": {
        "type": "Feature",
        "geometry": {
          "type": "LineString",
          "coordinates": [
            [
              19.922207275,
              50.059489429
            ],
            [
              19.923394983,
              50.059479986
            ]
          ]
        },
        "properties": {
          "layer": "road_context",
          "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
          "distance_m": 12.0,
          "category": "gminna",
          "road_class": "droga lokalna"
        }
      },
      "link_geojson": null
    },
    "search_radius_m": 25.0,
    "searched_radii_m": [
      25.0
    ],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": true,
    "intersecting_road_count": 2,
    "touching_road_count": 1,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "partial_coverage": {
    "schema_version": "1.1",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": {
      "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
      "distance_m": 12.0,
      "relation": "disjoint",
      "geometry_kind": "carriageway_axis",
      "category": "gminna",
      "road_class": "droga lokalna",
      "road_number": null,
      "street_name": "ul. Przykładowa",
      "surface_material": "masa bitumiczna",
      "surface_width_m": 6.0,
      "position": "na powierzchni gruntu",
      "feature_version": "2026-01-22T00:00:00+00:00",
      "road_geojson": {
        "type": "Feature",
        "geometry": {
          "type": "LineString",
          "coordinates": [
            [
              19.922207275,
              50.059489429
            ],
            [
              19.923394983,
              50.059479986
            ]
          ]
        },
        "properties": {
          "layer": "road_context",
          "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
          "distance_m": 12.0,
          "category": "gminna",
          "road_class": "droga lokalna"
        }
      },
      "link_geojson": {
        "type": "Feature",
        "geometry": {
          "type": "LineString",
          "coordinates": [
            [
              19.922768267,
              50.059592933
            ],
            [
              19.922766196,
              50.059484987
            ]
          ]
        },
        "properties": {
          "layer": "road_context_link",
          "road_id": "28BA1C51-4E6D-8554-E053-CC2BA8C0F941",
          "distance_m": 12.0,
          "category": "gminna",
          "road_class": "droga lokalna"
        }
      }
    },
    "search_radius_m": 25.0,
    "searched_radii_m": [
      25.0
    ],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": false,
    "intersecting_road_count": 0,
    "touching_road_count": 0,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": [
      "Obszar do znalezionej drogi wykracza poza zasięg zaimportowanego powiatu."
    ]
  },
  "no_match": {
    "schema_version": "1.1",
    "status": "no_match",
    "reason_code": "SEARCH_RADIUS_EXHAUSTED",
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": null,
    "search_radius_m": 500.0,
    "searched_radii_m": [
      25.0,
      50.0,
      100.0,
      250.0,
      500.0
    ],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": true,
    "intersecting_road_count": null,
    "touching_road_count": null,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "no_coverage": {
    "schema_version": "1.1",
    "status": "no_coverage",
    "reason_code": "OUTSIDE_COVERAGE",
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": null,
    "search_radius_m": null,
    "searched_radii_m": [],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": null,
    "intersecting_road_count": null,
    "touching_road_count": null,
    "release": null,
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "unavailable": {
    "schema_version": "1.1",
    "status": "unavailable",
    "reason_code": "QUERY_TIMEOUT",
    "distance_reference": "parcel_polygon_to_carriageway_axis",
    "nearest": null,
    "search_radius_m": null,
    "searched_radii_m": [],
    "max_search_radius_m": 500.0,
    "candidate_limit": 25,
    "search_area_within_coverage": null,
    "intersecting_road_count": null,
    "touching_road_count": null,
    "release": null,
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Bliskość lub sąsiedztwo geometryczne nie jest potwierdzeniem prawnego dostępu działki do drogi publicznej.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  }
};

export const BUILDINGS_CASES: Record<string, NeighbourBuildingsResult> = {
  "available": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": 2400.0,
    "on_parcel": {
      "count": 2,
      "union_area_in_parcel_sqm": 194.0,
      "coverage_pct": 8.0833
    },
    "buffers": [
      {
        "radius_m": 50.0,
        "ring_area_sqm": 17841.3712,
        "count": 2,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 150.0,
        "union_area_in_ring_sqm": 150.0,
        "built_share_pct": 0.8407,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      },
      {
        "radius_m": 100.0,
        "ring_area_sqm": 51365.4849,
        "count": 3,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 250.0,
        "union_area_in_ring_sqm": 250.0,
        "built_share_pct": 0.4867,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      },
      {
        "radius_m": 200.0,
        "ring_area_sqm": 165461.9396,
        "count": 3,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 250.0,
        "union_area_in_ring_sqm": 250.0,
        "built_share_pct": 0.1511,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      }
    ],
    "buildings": [
      {
        "building_id": "B-0001",
        "distance_m": 0.0,
        "relation": "on_parcel",
        "overlap_with_parcel_sqm": 144.0,
        "footprint_sqm": 144.0,
        "general_function": "budynki mieszkalne",
        "detailed_function": "budynek jednorodzinny",
        "predominant_function": "budynek jednorodzinny",
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.922658208,
                  50.059683776
                ],
                [
                  19.922660278,
                  50.059791722
                ],
                [
                  19.922492601,
                  50.059793055
                ],
                [
                  19.922490531,
                  50.059685109
                ],
                [
                  19.922658208,
                  50.059683776
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0001",
            "relation": "on_parcel",
            "distance_m": 0.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "B-0002",
        "distance_m": 0.0,
        "relation": "straddling",
        "overlap_with_parcel_sqm": 50.0,
        "footprint_sqm": 100.0,
        "general_function": "budynki produkcyjne, usługowe i gospodarcze dla rolnictwa",
        "detailed_function": "budynek gospodarczy",
        "predominant_function": "budynek gospodarczy",
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923259914,
                  50.059723976
                ],
                [
                  19.92326164,
                  50.059813931
                ],
                [
                  19.923121909,
                  50.059815042
                ],
                [
                  19.923120183,
                  50.059725087
                ],
                [
                  19.923259914,
                  50.059723976
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0002",
            "relation": "straddling",
            "distance_m": 0.0,
            "floors": 1,
            "function": "budynki produkcyjne, usługowe i gospodarcze dla rolnictwa"
          }
        }
      },
      {
        "building_id": "B-0003",
        "distance_m": 20.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 100.0,
        "general_function": "budynki mieszkalne",
        "detailed_function": "budynek jednorodzinny",
        "predominant_function": "budynek jednorodzinny",
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.922071338,
                  50.05968844
                ],
                [
                  19.922073062,
                  50.059778395
                ],
                [
                  19.921933331,
                  50.059779505
                ],
                [
                  19.921931607,
                  50.05968955
                ],
                [
                  19.922071338,
                  50.05968844
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0003",
            "relation": "neighbour",
            "distance_m": 20.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      }
    ],
    "buildings_truncated": false,
    "listed_radius_m": 50.0,
    "candidates_considered": 4,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "crowded": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": 2400.0,
    "on_parcel": {
      "count": 0,
      "union_area_in_parcel_sqm": 0.0,
      "coverage_pct": 0.0
    },
    "buffers": [
      {
        "radius_m": 50.0,
        "ring_area_sqm": 17841.3712,
        "count": 30,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 45.0,
        "union_area_in_ring_sqm": 45.0,
        "built_share_pct": 0.2522,
        "min_distance_m": 2.0,
        "footprint_min_sqm": 1.5,
        "footprint_median_sqm": 1.5,
        "footprint_max_sqm": 1.5
      },
      {
        "radius_m": 100.0,
        "ring_area_sqm": 51365.4849,
        "count": 30,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 45.0,
        "union_area_in_ring_sqm": 45.0,
        "built_share_pct": 0.0876,
        "min_distance_m": 2.0,
        "footprint_min_sqm": 1.5,
        "footprint_median_sqm": 1.5,
        "footprint_max_sqm": 1.5
      },
      {
        "radius_m": 200.0,
        "ring_area_sqm": 165461.9396,
        "count": 30,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 45.0,
        "union_area_in_ring_sqm": 45.0,
        "built_share_pct": 0.0272,
        "min_distance_m": 2.0,
        "footprint_min_sqm": 1.5,
        "footprint_median_sqm": 1.5,
        "footprint_max_sqm": 1.5
      }
    ],
    "buildings": [
      {
        "building_id": "CROWD-000-0000-0000",
        "distance_m": 2.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923229378,
                  50.059589266
                ],
                [
                  19.923229637,
                  50.059602759
                ],
                [
                  19.923215664,
                  50.05960287
                ],
                [
                  19.923215405,
                  50.059589377
                ],
                [
                  19.923229378,
                  50.059589266
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-000-0000-0000",
            "relation": "neighbour",
            "distance_m": 2.0,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-010-0000-0000",
        "distance_m": 2.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923229723,
                  50.059607257
                ],
                [
                  19.923229982,
                  50.05962075
                ],
                [
                  19.923216009,
                  50.059620861
                ],
                [
                  19.92321575,
                  50.059607368
                ],
                [
                  19.923229723,
                  50.059607257
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-010-0000-0000",
            "relation": "neighbour",
            "distance_m": 2.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-020-0000-0000",
        "distance_m": 2.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923230068,
                  50.059625248
                ],
                [
                  19.923230327,
                  50.059638741
                ],
                [
                  19.923216354,
                  50.059638852
                ],
                [
                  19.923216095,
                  50.059625359
                ],
                [
                  19.923230068,
                  50.059625248
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-020-0000-0000",
            "relation": "neighbour",
            "distance_m": 2.0,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-001-0000-0000",
        "distance_m": 3.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923250337,
                  50.059589099
                ],
                [
                  19.923250596,
                  50.059602592
                ],
                [
                  19.923236623,
                  50.059602703
                ],
                [
                  19.923236364,
                  50.05958921
                ],
                [
                  19.923250337,
                  50.059589099
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-001-0000-0000",
            "relation": "neighbour",
            "distance_m": 3.5,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-011-0000-0000",
        "distance_m": 3.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923250683,
                  50.05960709
                ],
                [
                  19.923250942,
                  50.059620583
                ],
                [
                  19.923236969,
                  50.059620694
                ],
                [
                  19.92323671,
                  50.059607201
                ],
                [
                  19.923250683,
                  50.05960709
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-011-0000-0000",
            "relation": "neighbour",
            "distance_m": 3.5,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-021-0000-0000",
        "distance_m": 3.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923251028,
                  50.059625081
                ],
                [
                  19.923251287,
                  50.059638574
                ],
                [
                  19.923237314,
                  50.059638685
                ],
                [
                  19.923237055,
                  50.059625192
                ],
                [
                  19.923251028,
                  50.059625081
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-021-0000-0000",
            "relation": "neighbour",
            "distance_m": 3.5,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-002-0000-0000",
        "distance_m": 5.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923271297,
                  50.059588932
                ],
                [
                  19.923271556,
                  50.059602426
                ],
                [
                  19.923257583,
                  50.059602537
                ],
                [
                  19.923257324,
                  50.059589043
                ],
                [
                  19.923271297,
                  50.059588932
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-002-0000-0000",
            "relation": "neighbour",
            "distance_m": 5.0,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-012-0000-0000",
        "distance_m": 5.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923271642,
                  50.059606923
                ],
                [
                  19.923271901,
                  50.059620417
                ],
                [
                  19.923257928,
                  50.059620528
                ],
                [
                  19.923257669,
                  50.059607034
                ],
                [
                  19.923271642,
                  50.059606923
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-012-0000-0000",
            "relation": "neighbour",
            "distance_m": 5.0,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-022-0000-0000",
        "distance_m": 5.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923271988,
                  50.059624914
                ],
                [
                  19.923272247,
                  50.059638408
                ],
                [
                  19.923258274,
                  50.059638519
                ],
                [
                  19.923258015,
                  50.059625025
                ],
                [
                  19.923271988,
                  50.059624914
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-022-0000-0000",
            "relation": "neighbour",
            "distance_m": 5.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-003-0000-0000",
        "distance_m": 6.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923292257,
                  50.059588766
                ],
                [
                  19.923292516,
                  50.059602259
                ],
                [
                  19.923278543,
                  50.05960237
                ],
                [
                  19.923278284,
                  50.059588877
                ],
                [
                  19.923292257,
                  50.059588766
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-003-0000-0000",
            "relation": "neighbour",
            "distance_m": 6.5,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-013-0000-0000",
        "distance_m": 6.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923292602,
                  50.059606757
                ],
                [
                  19.923292861,
                  50.05962025
                ],
                [
                  19.923278888,
                  50.059620361
                ],
                [
                  19.923278629,
                  50.059606868
                ],
                [
                  19.923292602,
                  50.059606757
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-013-0000-0000",
            "relation": "neighbour",
            "distance_m": 6.5,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-023-0000-0000",
        "distance_m": 6.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923292947,
                  50.059624748
                ],
                [
                  19.923293206,
                  50.059638241
                ],
                [
                  19.923279233,
                  50.059638352
                ],
                [
                  19.923278974,
                  50.059624859
                ],
                [
                  19.923292947,
                  50.059624748
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-023-0000-0000",
            "relation": "neighbour",
            "distance_m": 6.5,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-004-0000-0000",
        "distance_m": 8.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923313216,
                  50.059588599
                ],
                [
                  19.923313475,
                  50.059602092
                ],
                [
                  19.923299502,
                  50.059602203
                ],
                [
                  19.923299243,
                  50.05958871
                ],
                [
                  19.923313216,
                  50.059588599
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-004-0000-0000",
            "relation": "neighbour",
            "distance_m": 8.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-014-0000-0000",
        "distance_m": 8.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923313562,
                  50.05960659
                ],
                [
                  19.923313821,
                  50.059620083
                ],
                [
                  19.923299848,
                  50.059620194
                ],
                [
                  19.923299589,
                  50.059606701
                ],
                [
                  19.923313562,
                  50.05960659
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-014-0000-0000",
            "relation": "neighbour",
            "distance_m": 8.0,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-024-0000-0000",
        "distance_m": 8.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923313907,
                  50.059624581
                ],
                [
                  19.923314166,
                  50.059638074
                ],
                [
                  19.923300193,
                  50.059638185
                ],
                [
                  19.923299934,
                  50.059624692
                ],
                [
                  19.923313907,
                  50.059624581
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-024-0000-0000",
            "relation": "neighbour",
            "distance_m": 8.0,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-005-0000-0000",
        "distance_m": 9.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923334176,
                  50.059588432
                ],
                [
                  19.923334435,
                  50.059601925
                ],
                [
                  19.923320462,
                  50.059602037
                ],
                [
                  19.923320203,
                  50.059588543
                ],
                [
                  19.923334176,
                  50.059588432
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-005-0000-0000",
            "relation": "neighbour",
            "distance_m": 9.5,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-015-0000-0000",
        "distance_m": 9.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923334521,
                  50.059606423
                ],
                [
                  19.92333478,
                  50.059619916
                ],
                [
                  19.923320807,
                  50.059620028
                ],
                [
                  19.923320548,
                  50.059606534
                ],
                [
                  19.923334521,
                  50.059606423
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-015-0000-0000",
            "relation": "neighbour",
            "distance_m": 9.5,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-025-0000-0000",
        "distance_m": 9.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923334867,
                  50.059624414
                ],
                [
                  19.923335126,
                  50.059637907
                ],
                [
                  19.923321152,
                  50.059638018
                ],
                [
                  19.923320893,
                  50.059624525
                ],
                [
                  19.923334867,
                  50.059624414
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-025-0000-0000",
            "relation": "neighbour",
            "distance_m": 9.5,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-006-0000-0000",
        "distance_m": 11.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923355135,
                  50.059588265
                ],
                [
                  19.923355394,
                  50.059601759
                ],
                [
                  19.923341421,
                  50.05960187
                ],
                [
                  19.923341162,
                  50.059588377
                ],
                [
                  19.923355135,
                  50.059588265
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-006-0000-0000",
            "relation": "neighbour",
            "distance_m": 11.0,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-016-0000-0000",
        "distance_m": 11.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923355481,
                  50.059606256
                ],
                [
                  19.92335574,
                  50.05961975
                ],
                [
                  19.923341767,
                  50.059619861
                ],
                [
                  19.923341508,
                  50.059606368
                ],
                [
                  19.923355481,
                  50.059606256
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-016-0000-0000",
            "relation": "neighbour",
            "distance_m": 11.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-026-0000-0000",
        "distance_m": 11.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923355826,
                  50.059624247
                ],
                [
                  19.923356085,
                  50.059637741
                ],
                [
                  19.923342112,
                  50.059637852
                ],
                [
                  19.923341853,
                  50.059624359
                ],
                [
                  19.923355826,
                  50.059624247
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-026-0000-0000",
            "relation": "neighbour",
            "distance_m": 11.0,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-007-0000-0000",
        "distance_m": 12.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923376095,
                  50.059588099
                ],
                [
                  19.923376354,
                  50.059601592
                ],
                [
                  19.923362381,
                  50.059601703
                ],
                [
                  19.923362122,
                  50.05958821
                ],
                [
                  19.923376095,
                  50.059588099
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-007-0000-0000",
            "relation": "neighbour",
            "distance_m": 12.5,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-017-0000-0000",
        "distance_m": 12.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.92337644,
                  50.05960609
                ],
                [
                  19.923376699,
                  50.059619583
                ],
                [
                  19.923362726,
                  50.059619694
                ],
                [
                  19.923362467,
                  50.059606201
                ],
                [
                  19.92337644,
                  50.05960609
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-017-0000-0000",
            "relation": "neighbour",
            "distance_m": 12.5,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-027-0000-0000",
        "distance_m": 12.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923376786,
                  50.059624081
                ],
                [
                  19.923377045,
                  50.059637574
                ],
                [
                  19.923363072,
                  50.059637685
                ],
                [
                  19.923362813,
                  50.059624192
                ],
                [
                  19.923376786,
                  50.059624081
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-027-0000-0000",
            "relation": "neighbour",
            "distance_m": 12.5,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-008-0000-0000",
        "distance_m": 14.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923397055,
                  50.059587932
                ],
                [
                  19.923397314,
                  50.059601425
                ],
                [
                  19.923383341,
                  50.059601536
                ],
                [
                  19.923383082,
                  50.059588043
                ],
                [
                  19.923397055,
                  50.059587932
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-008-0000-0000",
            "relation": "neighbour",
            "distance_m": 14.0,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-018-0000-0000",
        "distance_m": 14.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.9233974,
                  50.059605923
                ],
                [
                  19.923397659,
                  50.059619416
                ],
                [
                  19.923383686,
                  50.059619527
                ],
                [
                  19.923383427,
                  50.059606034
                ],
                [
                  19.9233974,
                  50.059605923
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-018-0000-0000",
            "relation": "neighbour",
            "distance_m": 14.0,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-028-0000-0000",
        "distance_m": 14.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923397745,
                  50.059623914
                ],
                [
                  19.923398004,
                  50.059637407
                ],
                [
                  19.923384031,
                  50.059637518
                ],
                [
                  19.923383772,
                  50.059624025
                ],
                [
                  19.923397745,
                  50.059623914
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-028-0000-0000",
            "relation": "neighbour",
            "distance_m": 14.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-009-0000-0000",
        "distance_m": 15.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923418014,
                  50.059587765
                ],
                [
                  19.923418273,
                  50.059601258
                ],
                [
                  19.9234043,
                  50.05960137
                ],
                [
                  19.923404041,
                  50.059587876
                ],
                [
                  19.923418014,
                  50.059587765
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-009-0000-0000",
            "relation": "neighbour",
            "distance_m": 15.5,
            "floors": 1,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-019-0000-0000",
        "distance_m": 15.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.92341836,
                  50.059605756
                ],
                [
                  19.923418619,
                  50.059619249
                ],
                [
                  19.923404646,
                  50.059619361
                ],
                [
                  19.923404387,
                  50.059605867
                ],
                [
                  19.92341836,
                  50.059605756
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-019-0000-0000",
            "relation": "neighbour",
            "distance_m": 15.5,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "CROWD-029-0000-0000",
        "distance_m": 15.5,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 1.5,
        "general_function": "budynki mieszkalne",
        "detailed_function": null,
        "predominant_function": null,
        "floors": 3,
        "geometry_source": "EGiB",
        "feature_version": null,
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923418705,
                  50.059623747
                ],
                [
                  19.923418964,
                  50.05963724
                ],
                [
                  19.923404991,
                  50.059637352
                ],
                [
                  19.923404732,
                  50.059623858
                ],
                [
                  19.923418705,
                  50.059623747
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "CROWD-029-0000-0000",
            "relation": "neighbour",
            "distance_m": 15.5,
            "floors": 3,
            "function": "budynki mieszkalne"
          }
        }
      }
    ],
    "buildings_truncated": false,
    "listed_radius_m": 50.0,
    "candidates_considered": 30,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "empty": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": 2400.0,
    "on_parcel": {
      "count": 0,
      "union_area_in_parcel_sqm": 0.0,
      "coverage_pct": 0.0
    },
    "buffers": [
      {
        "radius_m": 50.0,
        "ring_area_sqm": 17841.3712,
        "count": 0,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 0.0,
        "union_area_in_ring_sqm": 0.0,
        "built_share_pct": 0.0,
        "min_distance_m": null,
        "footprint_min_sqm": null,
        "footprint_median_sqm": null,
        "footprint_max_sqm": null
      },
      {
        "radius_m": 100.0,
        "ring_area_sqm": 51365.4849,
        "count": 0,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 0.0,
        "union_area_in_ring_sqm": 0.0,
        "built_share_pct": 0.0,
        "min_distance_m": null,
        "footprint_min_sqm": null,
        "footprint_median_sqm": null,
        "footprint_max_sqm": null
      },
      {
        "radius_m": 200.0,
        "ring_area_sqm": 165461.9396,
        "count": 0,
        "straddling_parcel_count": 0,
        "footprint_area_in_ring_sqm": 0.0,
        "union_area_in_ring_sqm": 0.0,
        "built_share_pct": 0.0,
        "min_distance_m": null,
        "footprint_min_sqm": null,
        "footprint_median_sqm": null,
        "footprint_max_sqm": null
      }
    ],
    "buildings": [],
    "buildings_truncated": false,
    "listed_radius_m": 50.0,
    "candidates_considered": 0,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "partial_coverage": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": 2400.0,
    "on_parcel": {
      "count": 2,
      "union_area_in_parcel_sqm": 194.0,
      "coverage_pct": 8.0833
    },
    "buffers": [
      {
        "radius_m": 50.0,
        "ring_area_sqm": 17841.3712,
        "count": 2,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 150.0,
        "union_area_in_ring_sqm": 150.0,
        "built_share_pct": 0.8407,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      },
      {
        "radius_m": 100.0,
        "ring_area_sqm": 51365.4849,
        "count": 3,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 250.0,
        "union_area_in_ring_sqm": 250.0,
        "built_share_pct": 0.4867,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      },
      {
        "radius_m": 200.0,
        "ring_area_sqm": 165461.9396,
        "count": 3,
        "straddling_parcel_count": 1,
        "footprint_area_in_ring_sqm": 250.0,
        "union_area_in_ring_sqm": 250.0,
        "built_share_pct": 0.1511,
        "min_distance_m": 0.0,
        "footprint_min_sqm": 100.0,
        "footprint_median_sqm": 100.0,
        "footprint_max_sqm": 100.0
      }
    ],
    "buildings": [
      {
        "building_id": "B-0001",
        "distance_m": 0.0,
        "relation": "on_parcel",
        "overlap_with_parcel_sqm": 144.0,
        "footprint_sqm": 144.0,
        "general_function": "budynki mieszkalne",
        "detailed_function": "budynek jednorodzinny",
        "predominant_function": "budynek jednorodzinny",
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.922658208,
                  50.059683776
                ],
                [
                  19.922660278,
                  50.059791722
                ],
                [
                  19.922492601,
                  50.059793055
                ],
                [
                  19.922490531,
                  50.059685109
                ],
                [
                  19.922658208,
                  50.059683776
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0001",
            "relation": "on_parcel",
            "distance_m": 0.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      },
      {
        "building_id": "B-0002",
        "distance_m": 0.0,
        "relation": "straddling",
        "overlap_with_parcel_sqm": 50.0,
        "footprint_sqm": 100.0,
        "general_function": "budynki produkcyjne, usługowe i gospodarcze dla rolnictwa",
        "detailed_function": "budynek gospodarczy",
        "predominant_function": "budynek gospodarczy",
        "floors": 1,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.923259914,
                  50.059723976
                ],
                [
                  19.92326164,
                  50.059813931
                ],
                [
                  19.923121909,
                  50.059815042
                ],
                [
                  19.923120183,
                  50.059725087
                ],
                [
                  19.923259914,
                  50.059723976
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0002",
            "relation": "straddling",
            "distance_m": 0.0,
            "floors": 1,
            "function": "budynki produkcyjne, usługowe i gospodarcze dla rolnictwa"
          }
        }
      },
      {
        "building_id": "B-0003",
        "distance_m": 20.0,
        "relation": "neighbour",
        "overlap_with_parcel_sqm": 0.0,
        "footprint_sqm": 100.0,
        "general_function": "budynki mieszkalne",
        "detailed_function": "budynek jednorodzinny",
        "predominant_function": "budynek jednorodzinny",
        "floors": 2,
        "geometry_source": "EGiB",
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "Polygon",
            "coordinates": [
              [
                [
                  19.922071338,
                  50.05968844
                ],
                [
                  19.922073062,
                  50.059778395
                ],
                [
                  19.921933331,
                  50.059779505
                ],
                [
                  19.921931607,
                  50.05968955
                ],
                [
                  19.922071338,
                  50.05968844
                ]
              ]
            ]
          },
          "properties": {
            "layer": "neighbour_buildings",
            "building_id": "B-0003",
            "relation": "neighbour",
            "distance_m": 20.0,
            "floors": 2,
            "function": "budynki mieszkalne"
          }
        }
      }
    ],
    "buildings_truncated": false,
    "listed_radius_m": 50.0,
    "candidates_considered": 4,
    "search_area_within_coverage": false,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "no_coverage": {
    "schema_version": "1.2",
    "status": "no_coverage",
    "reason_code": "OUTSIDE_COVERAGE",
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": null,
    "on_parcel": null,
    "buffers": [],
    "buildings": [],
    "buildings_truncated": false,
    "listed_radius_m": null,
    "candidates_considered": null,
    "search_area_within_coverage": null,
    "release": null,
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "unavailable": {
    "schema_version": "1.2",
    "status": "unavailable",
    "reason_code": "QUERY_TIMEOUT",
    "neighbour_parcel_indicators_status": "unknown",
    "neighbour_parcel_indicators_reason": "NEIGHBOUR_PARCEL_GEOMETRY_NOT_AVAILABLE",
    "ring_definition": "buffer(parcel, r) - parcel",
    "distance_reference": "parcel_polygon_to_building_footprint",
    "buffers_m": [
      50.0,
      100.0,
      200.0
    ],
    "parcel_area_sqm": null,
    "on_parcel": null,
    "buffers": [],
    "buildings": [],
    "buildings_truncated": false,
    "listed_radius_m": null,
    "candidates_considered": null,
    "search_area_within_coverage": null,
    "release": null,
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "interpretation_note": "Kontekst istniejącej zabudowy z obrysów BDOT10k (w większości z EGiB): opis tego, co stoi w otoczeniu działki, a nie ocena możliwości zabudowy. Dane bez nazw i właścicieli; stan na datę wskazaną przy wydaniu danych.",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  }
};

export const POWER_LINES_CASES: Record<string, PowerLinesResult> = {
  "available": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": {
      "count": 3,
      "medium_count": 1,
      "high_count": 1,
      "extra_high_count": 1,
      "unknown_class_count": 0,
      "intersecting_count": 1,
      "within_indicative_strip_count": 1,
      "nearest_distance_m": 0.0
    },
    "lines": [
      {
        "line_id": "28BA1C52-0001-8554-E053-CC2BA8C0F941",
        "distance_m": 0.0,
        "relation": "intersects",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922342176,
                50.059236445
              ],
              [
                19.922362873,
                50.060315904
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0001-8554-E053-CC2BA8C0F941",
            "distance_m": 0.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0002-8554-E053-CC2BA8C0F941",
        "distance_m": 61.5,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921482838,
                50.05924327
              ],
              [
                19.921503517,
                50.06032273
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0002-8554-E053-CC2BA8C0F941",
            "distance_m": 61.5,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0003-8554-E053-CC2BA8C0F941",
        "distance_m": 148.25,
        "relation": "disjoint",
        "voltage_class": "extra_high",
        "kind": "linia elektroenergetyczna najwyższego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 32.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.920270683,
                50.059252887
              ],
              [
                19.920291334,
                50.060332347
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0003-8554-E053-CC2BA8C0F941",
            "distance_m": 148.25,
            "voltage_class": "extra_high",
            "kind": "linia elektroenergetyczna najwyższego napięcia"
          }
        }
      }
    ],
    "lines_truncated": false,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "crowded": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 40,
    "summary": {
      "count": 30,
      "medium_count": 15,
      "high_count": 15,
      "extra_high_count": 0,
      "unknown_class_count": 0,
      "intersecting_count": 0,
      "within_indicative_strip_count": 8,
      "nearest_distance_m": 5.0
    },
    "lines": [
      {
        "line_id": "28BA1C52-0064-8554-E053-CC2BA8C0F941",
        "distance_m": 5.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922272311,
                50.059237
              ],
              [
                19.922293007,
                50.060316459
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0064-8554-E053-CC2BA8C0F941",
            "distance_m": 5.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0065-8554-E053-CC2BA8C0F941",
        "distance_m": 6.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922258338,
                50.059237111
              ],
              [
                19.922279034,
                50.06031657
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0065-8554-E053-CC2BA8C0F941",
            "distance_m": 6.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0066-8554-E053-CC2BA8C0F941",
        "distance_m": 7.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922244365,
                50.059237222
              ],
              [
                19.92226506,
                50.060316681
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0066-8554-E053-CC2BA8C0F941",
            "distance_m": 7.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0067-8554-E053-CC2BA8C0F941",
        "distance_m": 8.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922230392,
                50.059237333
              ],
              [
                19.922251087,
                50.060316792
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0067-8554-E053-CC2BA8C0F941",
            "distance_m": 8.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0068-8554-E053-CC2BA8C0F941",
        "distance_m": 9.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922216419,
                50.059237444
              ],
              [
                19.922237114,
                50.060316903
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0068-8554-E053-CC2BA8C0F941",
            "distance_m": 9.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0069-8554-E053-CC2BA8C0F941",
        "distance_m": 10.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922202446,
                50.059237555
              ],
              [
                19.922223141,
                50.060317014
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0069-8554-E053-CC2BA8C0F941",
            "distance_m": 10.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006A-8554-E053-CC2BA8C0F941",
        "distance_m": 11.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922188473,
                50.059237666
              ],
              [
                19.922209167,
                50.060317125
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006A-8554-E053-CC2BA8C0F941",
            "distance_m": 11.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006B-8554-E053-CC2BA8C0F941",
        "distance_m": 12.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.9221745,
                50.059237777
              ],
              [
                19.922195194,
                50.060317236
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006B-8554-E053-CC2BA8C0F941",
            "distance_m": 12.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006C-8554-E053-CC2BA8C0F941",
        "distance_m": 13.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922160527,
                50.059237888
              ],
              [
                19.922181221,
                50.060317347
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006C-8554-E053-CC2BA8C0F941",
            "distance_m": 13.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006D-8554-E053-CC2BA8C0F941",
        "distance_m": 14.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922146554,
                50.059237999
              ],
              [
                19.922167247,
                50.060317458
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006D-8554-E053-CC2BA8C0F941",
            "distance_m": 14.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006E-8554-E053-CC2BA8C0F941",
        "distance_m": 15.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922132581,
                50.05923811
              ],
              [
                19.922153274,
                50.060317569
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006E-8554-E053-CC2BA8C0F941",
            "distance_m": 15.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006F-8554-E053-CC2BA8C0F941",
        "distance_m": 16.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922118608,
                50.059238221
              ],
              [
                19.922139301,
                50.06031768
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006F-8554-E053-CC2BA8C0F941",
            "distance_m": 16.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0070-8554-E053-CC2BA8C0F941",
        "distance_m": 17.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922104635,
                50.059238332
              ],
              [
                19.922125328,
                50.060317791
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0070-8554-E053-CC2BA8C0F941",
            "distance_m": 17.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0071-8554-E053-CC2BA8C0F941",
        "distance_m": 18.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922090662,
                50.059238443
              ],
              [
                19.922111354,
                50.060317902
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0071-8554-E053-CC2BA8C0F941",
            "distance_m": 18.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0072-8554-E053-CC2BA8C0F941",
        "distance_m": 19.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922076689,
                50.059238554
              ],
              [
                19.922097381,
                50.060318013
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0072-8554-E053-CC2BA8C0F941",
            "distance_m": 19.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0073-8554-E053-CC2BA8C0F941",
        "distance_m": 20.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922062716,
                50.059238665
              ],
              [
                19.922083408,
                50.060318124
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0073-8554-E053-CC2BA8C0F941",
            "distance_m": 20.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0074-8554-E053-CC2BA8C0F941",
        "distance_m": 21.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922048743,
                50.059238776
              ],
              [
                19.922069435,
                50.060318235
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0074-8554-E053-CC2BA8C0F941",
            "distance_m": 21.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0075-8554-E053-CC2BA8C0F941",
        "distance_m": 22.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922034771,
                50.059238887
              ],
              [
                19.922055461,
                50.060318346
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0075-8554-E053-CC2BA8C0F941",
            "distance_m": 22.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0076-8554-E053-CC2BA8C0F941",
        "distance_m": 23.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922020798,
                50.059238998
              ],
              [
                19.922041488,
                50.060318457
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0076-8554-E053-CC2BA8C0F941",
            "distance_m": 23.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0077-8554-E053-CC2BA8C0F941",
        "distance_m": 24.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922006825,
                50.059239109
              ],
              [
                19.922027515,
                50.060318568
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0077-8554-E053-CC2BA8C0F941",
            "distance_m": 24.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0078-8554-E053-CC2BA8C0F941",
        "distance_m": 25.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921992852,
                50.05923922
              ],
              [
                19.922013541,
                50.060318679
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0078-8554-E053-CC2BA8C0F941",
            "distance_m": 25.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0079-8554-E053-CC2BA8C0F941",
        "distance_m": 26.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921978879,
                50.059239331
              ],
              [
                19.921999568,
                50.06031879
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0079-8554-E053-CC2BA8C0F941",
            "distance_m": 26.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007A-8554-E053-CC2BA8C0F941",
        "distance_m": 27.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921964906,
                50.059239442
              ],
              [
                19.921985595,
                50.060318901
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007A-8554-E053-CC2BA8C0F941",
            "distance_m": 27.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007B-8554-E053-CC2BA8C0F941",
        "distance_m": 28.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921950933,
                50.059239553
              ],
              [
                19.921971622,
                50.060319012
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007B-8554-E053-CC2BA8C0F941",
            "distance_m": 28.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007C-8554-E053-CC2BA8C0F941",
        "distance_m": 29.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.92193696,
                50.059239664
              ],
              [
                19.921957648,
                50.060319123
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007C-8554-E053-CC2BA8C0F941",
            "distance_m": 29.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007D-8554-E053-CC2BA8C0F941",
        "distance_m": 30.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921922987,
                50.059239775
              ],
              [
                19.921943675,
                50.060319234
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007D-8554-E053-CC2BA8C0F941",
            "distance_m": 30.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007E-8554-E053-CC2BA8C0F941",
        "distance_m": 31.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921909014,
                50.059239886
              ],
              [
                19.921929702,
                50.060319345
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007E-8554-E053-CC2BA8C0F941",
            "distance_m": 31.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007F-8554-E053-CC2BA8C0F941",
        "distance_m": 32.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921895041,
                50.059239997
              ],
              [
                19.921915728,
                50.060319456
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007F-8554-E053-CC2BA8C0F941",
            "distance_m": 32.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0080-8554-E053-CC2BA8C0F941",
        "distance_m": 33.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921881068,
                50.059240108
              ],
              [
                19.921901755,
                50.060319567
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0080-8554-E053-CC2BA8C0F941",
            "distance_m": 33.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0081-8554-E053-CC2BA8C0F941",
        "distance_m": 34.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921867095,
                50.059240219
              ],
              [
                19.921887782,
                50.060319678
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0081-8554-E053-CC2BA8C0F941",
            "distance_m": 34.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      }
    ],
    "lines_truncated": false,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": []
  },
  "truncated": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 29,
    "summary": {
      "count": 29,
      "medium_count": 14,
      "high_count": 15,
      "extra_high_count": 0,
      "unknown_class_count": 0,
      "intersecting_count": 0,
      "within_indicative_strip_count": 8,
      "nearest_distance_m": 5.0
    },
    "lines": [
      {
        "line_id": "28BA1C52-0064-8554-E053-CC2BA8C0F941",
        "distance_m": 5.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922272311,
                50.059237
              ],
              [
                19.922293007,
                50.060316459
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0064-8554-E053-CC2BA8C0F941",
            "distance_m": 5.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0065-8554-E053-CC2BA8C0F941",
        "distance_m": 6.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922258338,
                50.059237111
              ],
              [
                19.922279034,
                50.06031657
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0065-8554-E053-CC2BA8C0F941",
            "distance_m": 6.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0066-8554-E053-CC2BA8C0F941",
        "distance_m": 7.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922244365,
                50.059237222
              ],
              [
                19.92226506,
                50.060316681
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0066-8554-E053-CC2BA8C0F941",
            "distance_m": 7.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0067-8554-E053-CC2BA8C0F941",
        "distance_m": 8.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922230392,
                50.059237333
              ],
              [
                19.922251087,
                50.060316792
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0067-8554-E053-CC2BA8C0F941",
            "distance_m": 8.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0068-8554-E053-CC2BA8C0F941",
        "distance_m": 9.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922216419,
                50.059237444
              ],
              [
                19.922237114,
                50.060316903
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0068-8554-E053-CC2BA8C0F941",
            "distance_m": 9.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0069-8554-E053-CC2BA8C0F941",
        "distance_m": 10.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922202446,
                50.059237555
              ],
              [
                19.922223141,
                50.060317014
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0069-8554-E053-CC2BA8C0F941",
            "distance_m": 10.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006A-8554-E053-CC2BA8C0F941",
        "distance_m": 11.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922188473,
                50.059237666
              ],
              [
                19.922209167,
                50.060317125
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006A-8554-E053-CC2BA8C0F941",
            "distance_m": 11.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006B-8554-E053-CC2BA8C0F941",
        "distance_m": 12.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.9221745,
                50.059237777
              ],
              [
                19.922195194,
                50.060317236
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006B-8554-E053-CC2BA8C0F941",
            "distance_m": 12.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006C-8554-E053-CC2BA8C0F941",
        "distance_m": 13.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922160527,
                50.059237888
              ],
              [
                19.922181221,
                50.060317347
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006C-8554-E053-CC2BA8C0F941",
            "distance_m": 13.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006D-8554-E053-CC2BA8C0F941",
        "distance_m": 14.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922146554,
                50.059237999
              ],
              [
                19.922167247,
                50.060317458
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006D-8554-E053-CC2BA8C0F941",
            "distance_m": 14.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006E-8554-E053-CC2BA8C0F941",
        "distance_m": 15.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922132581,
                50.05923811
              ],
              [
                19.922153274,
                50.060317569
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006E-8554-E053-CC2BA8C0F941",
            "distance_m": 15.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-006F-8554-E053-CC2BA8C0F941",
        "distance_m": 16.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922118608,
                50.059238221
              ],
              [
                19.922139301,
                50.06031768
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-006F-8554-E053-CC2BA8C0F941",
            "distance_m": 16.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0070-8554-E053-CC2BA8C0F941",
        "distance_m": 17.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922104635,
                50.059238332
              ],
              [
                19.922125328,
                50.060317791
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0070-8554-E053-CC2BA8C0F941",
            "distance_m": 17.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0071-8554-E053-CC2BA8C0F941",
        "distance_m": 18.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922090662,
                50.059238443
              ],
              [
                19.922111354,
                50.060317902
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0071-8554-E053-CC2BA8C0F941",
            "distance_m": 18.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0072-8554-E053-CC2BA8C0F941",
        "distance_m": 19.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922076689,
                50.059238554
              ],
              [
                19.922097381,
                50.060318013
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0072-8554-E053-CC2BA8C0F941",
            "distance_m": 19.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0073-8554-E053-CC2BA8C0F941",
        "distance_m": 20.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922062716,
                50.059238665
              ],
              [
                19.922083408,
                50.060318124
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0073-8554-E053-CC2BA8C0F941",
            "distance_m": 20.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0074-8554-E053-CC2BA8C0F941",
        "distance_m": 21.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922048743,
                50.059238776
              ],
              [
                19.922069435,
                50.060318235
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0074-8554-E053-CC2BA8C0F941",
            "distance_m": 21.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0075-8554-E053-CC2BA8C0F941",
        "distance_m": 22.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922034771,
                50.059238887
              ],
              [
                19.922055461,
                50.060318346
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0075-8554-E053-CC2BA8C0F941",
            "distance_m": 22.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0076-8554-E053-CC2BA8C0F941",
        "distance_m": 23.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922020798,
                50.059238998
              ],
              [
                19.922041488,
                50.060318457
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0076-8554-E053-CC2BA8C0F941",
            "distance_m": 23.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0077-8554-E053-CC2BA8C0F941",
        "distance_m": 24.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922006825,
                50.059239109
              ],
              [
                19.922027515,
                50.060318568
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0077-8554-E053-CC2BA8C0F941",
            "distance_m": 24.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0078-8554-E053-CC2BA8C0F941",
        "distance_m": 25.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921992852,
                50.05923922
              ],
              [
                19.922013541,
                50.060318679
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0078-8554-E053-CC2BA8C0F941",
            "distance_m": 25.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0079-8554-E053-CC2BA8C0F941",
        "distance_m": 26.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921978879,
                50.059239331
              ],
              [
                19.921999568,
                50.06031879
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0079-8554-E053-CC2BA8C0F941",
            "distance_m": 26.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007A-8554-E053-CC2BA8C0F941",
        "distance_m": 27.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921964906,
                50.059239442
              ],
              [
                19.921985595,
                50.060318901
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007A-8554-E053-CC2BA8C0F941",
            "distance_m": 27.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007B-8554-E053-CC2BA8C0F941",
        "distance_m": 28.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921950933,
                50.059239553
              ],
              [
                19.921971622,
                50.060319012
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007B-8554-E053-CC2BA8C0F941",
            "distance_m": 28.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007C-8554-E053-CC2BA8C0F941",
        "distance_m": 29.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.92193696,
                50.059239664
              ],
              [
                19.921957648,
                50.060319123
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007C-8554-E053-CC2BA8C0F941",
            "distance_m": 29.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007D-8554-E053-CC2BA8C0F941",
        "distance_m": 30.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921922987,
                50.059239775
              ],
              [
                19.921943675,
                50.060319234
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007D-8554-E053-CC2BA8C0F941",
            "distance_m": 30.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007E-8554-E053-CC2BA8C0F941",
        "distance_m": 31.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921909014,
                50.059239886
              ],
              [
                19.921929702,
                50.060319345
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007E-8554-E053-CC2BA8C0F941",
            "distance_m": 31.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-007F-8554-E053-CC2BA8C0F941",
        "distance_m": 32.0,
        "relation": "disjoint",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921895041,
                50.059239997
              ],
              [
                19.921915728,
                50.060319456
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-007F-8554-E053-CC2BA8C0F941",
            "distance_m": 32.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0080-8554-E053-CC2BA8C0F941",
        "distance_m": 33.0,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921881068,
                50.059240108
              ],
              [
                19.921901755,
                50.060319567
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0080-8554-E053-CC2BA8C0F941",
            "distance_m": 33.0,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      }
    ],
    "lines_truncated": true,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": [
      "W promieniu 200 m jest więcej niż 29 linii — pokazano 29 najbliższych; zestawienie liczy tylko pokazane."
    ]
  },
  "partial_coverage": {
    "schema_version": "1.2",
    "status": "available",
    "reason_code": null,
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": {
      "count": 3,
      "medium_count": 1,
      "high_count": 1,
      "extra_high_count": 1,
      "unknown_class_count": 0,
      "intersecting_count": 1,
      "within_indicative_strip_count": 1,
      "nearest_distance_m": 0.0
    },
    "lines": [
      {
        "line_id": "28BA1C52-0001-8554-E053-CC2BA8C0F941",
        "distance_m": 0.0,
        "relation": "intersects",
        "voltage_class": "medium",
        "kind": "linia elektroenergetyczna średniego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 7.5,
        "within_indicative_strip": true,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.922342176,
                50.059236445
              ],
              [
                19.922362873,
                50.060315904
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0001-8554-E053-CC2BA8C0F941",
            "distance_m": 0.0,
            "voltage_class": "medium",
            "kind": "linia elektroenergetyczna średniego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0002-8554-E053-CC2BA8C0F941",
        "distance_m": 61.5,
        "relation": "disjoint",
        "voltage_class": "high",
        "kind": "linia elektroenergetyczna wysokiego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 18.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.921482838,
                50.05924327
              ],
              [
                19.921503517,
                50.06032273
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0002-8554-E053-CC2BA8C0F941",
            "distance_m": 61.5,
            "voltage_class": "high",
            "kind": "linia elektroenergetyczna wysokiego napięcia"
          }
        }
      },
      {
        "line_id": "28BA1C52-0003-8554-E053-CC2BA8C0F941",
        "distance_m": 148.25,
        "relation": "disjoint",
        "voltage_class": "extra_high",
        "kind": "linia elektroenergetyczna najwyższego napięcia",
        "existence_category": "eksploatowany",
        "length_in_radius_m": 120.0,
        "indicative_strip_half_width_m": 32.0,
        "within_indicative_strip": false,
        "feature_version": "2026-01-22T00:00:00+00:00",
        "geometry_geojson": {
          "type": "Feature",
          "geometry": {
            "type": "LineString",
            "coordinates": [
              [
                19.920270683,
                50.059252887
              ],
              [
                19.920291334,
                50.060332347
              ]
            ]
          },
          "properties": {
            "layer": "power_lines",
            "line_id": "28BA1C52-0003-8554-E053-CC2BA8C0F941",
            "distance_m": 148.25,
            "voltage_class": "extra_high",
            "kind": "linia elektroenergetyczna najwyższego napięcia"
          }
        }
      }
    ],
    "lines_truncated": false,
    "search_area_within_coverage": false,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.6,
      "manual_review_required": true,
      "data_as_of_status": "known"
    },
    "warnings": [
      "Promień 200 m wykracza poza zasięg zaimportowanego powiatu — linie poza zasięgiem nie zostały sprawdzone."
    ]
  },
  "no_match": {
    "schema_version": "1.2",
    "status": "no_match",
    "reason_code": "SEARCH_RADIUS_EXHAUSTED",
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": {
      "count": 0,
      "medium_count": 0,
      "high_count": 0,
      "extra_high_count": 0,
      "unknown_class_count": 0,
      "intersecting_count": 0,
      "within_indicative_strip_count": 0,
      "nearest_distance_m": null
    },
    "lines": [],
    "lines_truncated": false,
    "search_area_within_coverage": true,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.9,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": [
      "Nie znaleziono istniejących linii energetycznych BDOT10k w promieniu 200 m. Brak kandydata w ograniczonym zasięgu nie dowodzi braku linii."
    ]
  },
  "no_coverage": {
    "schema_version": "1.2",
    "status": "no_coverage",
    "reason_code": "OUTSIDE_COVERAGE",
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": null,
    "lines": [],
    "lines_truncated": false,
    "search_area_within_coverage": null,
    "release": null,
    "releases": [],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "OUTSIDE_COVERAGE",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Brak wydania BDOT10k dla działki — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": null,
      "data_as_of_basis": null,
      "data_as_of_reason": "Źródło nie podaje daty zestawu danych w dostępnej odpowiedzi.",
      "source_id": "bdot10k",
      "source_version": null,
      "artifact_sha256": null,
      "data_release_id": null,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://mapy.geoportal.gov.pl/wss/service/PZGIK/BDOT/WFS/PobieranieBDOT10k?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetCapabilities",
      "fetched_at": null,
      "response_status": null,
      "confidence": 0.0,
      "manual_review_required": false,
      "data_as_of_status": "unknown"
    },
    "warnings": [
      "Działka leży poza zasięgiem zaimportowanych powiatów BDOT10k — linii energetycznych nie sprawdzono. Nie oznacza to braku linii."
    ]
  },
  "class_not_imported": {
    "schema_version": "1.2",
    "status": "no_coverage",
    "reason_code": "POWER_LINES_NOT_IMPORTED",
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": null,
    "lines": [],
    "lines_truncated": false,
    "search_area_within_coverage": null,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.0,
      "manual_review_required": false,
      "data_as_of_status": "known"
    },
    "warnings": [
      "Wydanie BDOT10k tego powiatu nie zawiera klasy linii energetycznych (OT_SULN_L) — linii nie sprawdzono. Nie oznacza to braku linii."
    ]
  },
  "unavailable": {
    "schema_version": "1.2",
    "status": "unavailable",
    "reason_code": "QUERY_TIMEOUT",
    "distance_reference": "parcel_polygon_to_power_line_axis",
    "radius_m": 200.0,
    "candidate_limit": 25,
    "summary": null,
    "lines": [],
    "lines_truncated": false,
    "search_area_within_coverage": null,
    "release": {
      "data_release_id": 21,
      "version_label": "bdot10k-1261-1355c5a51538",
      "teryt_powiat": "1261",
      "data_as_of": "2026-01-22",
      "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "imported_at": "2026-09-02T09:00:00Z"
    },
    "releases": [
      {
        "data_release_id": 21,
        "version_label": "bdot10k-1261-1355c5a51538",
        "teryt_powiat": "1261",
        "data_as_of": "2026-01-22",
        "package_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
        "imported_at": "2026-09-02T09:00:00Z"
      }
    ],
    "nearest_substation": {
      "status": "no_coverage",
      "reason_code": "SUBSTATIONS_NOT_IMPORTED",
      "distance_reference": "parcel_polygon_to_substation_geometry",
      "radius_m": 5000.0,
      "distance_m": null,
      "tolerance_m": 10.0,
      "geometry_kind": null,
      "feature_id": null,
      "search_area_within_coverage": null,
      "interpretation_note": "Podstacja z BDOT10k (skala topograficzna): odległość zaokrąglona do 10 m, tolerancja ±10 m; to najbliższa podstacja wśród zaimportowanych powiatów, a nie dowód, że jest najbliższa w kraju. Nie informuje o możliwości przyłączenia ani o mocy; nie zastępuje uzgodnień z operatorem sieci.",
      "releases": [],
      "warnings": [
        "Wydanie BDOT10k tego powiatu nie zawiera klas podstacji elektroenergetycznych — podstacji nie sprawdzono. Nie oznacza to braku podstacji."
      ]
    },
    "interpretation_note": "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje uzgodnień z operatorem sieci.",
    "strip_disclaimer": "orientacyjne, nie zastępują uzgodnień z operatorem sieci",
    "source": {
      "data_as_of": "2026-01-22",
      "data_as_of_basis": "BDOT10k: data wersji obiektów w paczce",
      "data_as_of_reason": null,
      "source_id": "bdot10k",
      "source_version": "bdot10k-1261-1355c5a51538",
      "artifact_sha256": "ddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd4",
      "data_release_id": 21,
      "act_version": null,
      "source_name": "BDOT10k",
      "source_url": "https://opendata.geoportal.gov.pl/bdot10k/schemat2021/12/1261_GML.zip",
      "fetched_at": "2026-09-02T09:00:00Z",
      "response_status": null,
      "confidence": 0.0,
      "manual_review_required": true,
      "data_as_of_status": "known"
    },
    "warnings": [
      "Zapytanie o linie energetyczne nie powiodło się (QUERY_TIMEOUT) — odległości nie policzono."
    ]
  }
};
