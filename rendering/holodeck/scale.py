"""Relative staging heights for the shared floor in multi-Holo scenes."""
from services.holodeck.catalog import family

# Art direction in relative units. A standing adult of average height is 176.
# Change the group once to update all its costumes and alternate timelines.
HEIGHTS = {
  "Adira": 169, "Alexander": 178, "Amanda Grayson": 163, "Archer": 183,
  "Barclay": 186, "Batel": 168, "Benjamin Sisko": 185, "Beverly Crusher": 173,
  "Boimler": 175, "Booker": 184, "Chakotay": 183, "Chapel": 175,
  "Chekov": 168, "Cochrane": 198, "Culber": 176, "Damar": 186,
  "Data": 180, "Deanna Troi": 164, "Detmer": 170, "Dukat": 188,
  "Elim Garak": 179, "Elnor": 183, "Ezri Dax": 164, "Freeman": 168,
  "Georgiou": 164, "Gorn": 198, "Guinan": 165, "Hemmer": 180,
  "Icheb": 179, "Jack Crusher": 177, "Jadzia Dax": 182, "Jake": 190,
  "James T. Kirk": 177, "Jean-Luc Picard": 178, "Julian Bashir": 182,
  "Jurati": 168, "K'Ehleyr": 186, "Kathryn Janeway": 165, "Keiko": 160,
  "Kes": 159, "Khan": 182, "Kim": 180, "Kira Nerys": 171,
  "L'Rell": 182, "La Forge": 171, "La'an": 164, "Leeta": 170,
  "Lorca": 180, "Lwaxana Troi": 175, "M'Benga": 183, "Mariner": 170,
  "Martok": 186, "Mayweather": 180, "McCoy": 178, "Michael Burnham": 165,
  "Miles O'Brien": 180, "Morn": 182, "Mudd": 189, "Neelix": 165,
  "Nog": 151, "Number One": 180, "Odo": 182, "Ogawa": 164,
  "Ortegas": 170, "Pelia": 158, "Phlox": 176, "Pike": 183,
  "Pulaski": 167, "Q": 193, "Quark": 165, "Raffi": 172,
  "Rand": 170, "Ransom": 188, "Reed": 174, "Reno": 167,
  "Rios": 182, "Ro": 178, "Robert DeSoto": 181, "Rom": 170,
  "Rutherford": 180, "Sarek": 183, "Saru": 205, "Sato": 165,
  "Scotty": 180, "Seven": 174, "Shaxs": 198, "Shran": 170,
  "Spock": 184, "Stamets": 173, "Sulu": 173, "T'Pol": 168,
  "T'Pring": 175, "Tasha Yar": 173, "Tendi": 164, "The Doctor": 179,
  "Tilly": 170, "Tom Paris": 185, "Torres": 165, "Trip": 180,
  "Tuvok": 183, "Tyler": 184, "Uhura": 165, "Vash": 170,
  "Wesley": 180, "Weyoun": 170, "William Riker": 193, "Winn": 175,
  "Worf": 193, "Yates": 165,
  "Adam Soong": 180, "Airiam": 172, "Alandra": 170, "Altan": 180,
  "April": 189, "Arik": 180, "Barrows": 169, "Bateson": 184,
  "Billups": 182, "Boothby": 168, "Brahms": 170, "Braxton": 186,
  "Caleb": 183, "Cornwell": 169, "Craft": 187, "Dahj": 165,
  "Daniels": 190, "Darvin": 168, "Daystrom": 196, "Dr. Taylor": 175,
  "Eddington": 178, "Emil": 182, "Emmet": 182, "Gabrielle Burnham": 167,
  "Garrett": 166, "Jennifer": 166, "Joseph": 184, "Keeler": 166,
  "Kestra": 150, "Korby": 185, "Kore": 165, "Kyle": 177,
  "Landry": 169, "Larkin": 171, "Lefler": 165, "Leland": 185,
  "Lily": 168, "Lincoln": 194, "Locarno": 185, "Maddox": 180,
  "Marlena": 170, "Minuet": 171, "Owosekun": 168, "Pollard": 170,
  "Rhys": 182, "Sahil": 175, "Sam": 185, "Sela": 173,
  "Shaw": 187, "Shelby": 164, "Shinzon": 176, "Sidney": 168,
  "Sim": 180, "Soji": 165, "Sonya": 168, "Soong": 180,
  "Thomas Riker": 193, "Vance": 187, "Vic": 181, "Vina": 165,
  "West": 182, "William Boimler": 175, "Zimmerman": 179,
}
VARIANTS = {
  "moopsy_crew": 39,
  "nog_teenager_crew": 146, "nog_cadet_crew": 150,
  "wesley_acting_ensign_crew": 168, "wesley_sweater_crew": 165,
  "jake_writer_crew": 178, "dsc_saru_human_crew": 191,
}


# Visible height relative to the character's standing reference, by artwork.
# A wide seated pose still rests on the shared floor even when wider than tall.
# Ratios are calibrated from headshot-to-body feature matches against standing
# variants. Character height is applied separately by standing_height.
POSE_SCALE = {
  "alandra_laforge_assimilated_crew": 0.90,
  "archer_apology_crew": 0.64,
  "archer_dueling_crew": 0.85,
  "arex_acting_captain_crew": 0.96,
  "aurelio_crew": 0.96,
  "barclay_interfaced_crew": 0.96,
  "bochra_commodore_crew": 0.69,
  "boimler_displaced_crew": 0.96,
  "boothby_groundskeeper_crew": 0.65,
  "burnham_sneak_peak_crew": 0.62,
  "culber_jinaal_crew": 0.65,
  "data_henry_crew": 0.64,
  "data_professor_crew": 0.89,
  "dax_curzon_batleth_crew": 0.76,
  "dsc_adira_cellist_crew": 0.73,
  "dsc_burnham_at_jump_crew": 0.96,
  "dsc_burnham_trill_crew": 0.74,
  "dsc_mburnham_sr_crew": 0.69,
  "dsc_po_runaway_crew": 0.50,
  "dsc_rejac_torchbearer_crew": 0.93,
  "dsc_ryn_crew": 0.92,
  "dsc_spock_prisoner_crew": 0.72,
  "dsc_sukal_crew": 0.96,
  "elnor_crew": 0.95,
  "emory_erickson_crew": 0.78,
  "flint_crew": 0.92,
  "gaila_crew": 0.96,
  "garak_vst_crew": 0.78,
  "gorn_marooned_crew": 0.94,
  "harral_cadet_crew": 0.71,
  "kirk_butler_crew": 0.65,
  "kirk_judoka_crew": 0.96,
  "kirk_survivalist_crew": 0.67,
  "kova_tholl_crew": 0.61,
  "laforge_alanadale_crew": 0.80,
  "laforge_conditioned_crew": 0.90,
  "laforge_surata_crew": 0.55,
  "maah_captain_crew": 0.77,
  "mark_jameson_crew": 0.80,
  "mark_mollie_crew": 0.65,
  "mbenga_anthony_crew": 0.90,
  "mbenga_broken_circle_crew": 0.80,
  "mccoy_dress_uniform_crew": 0.94,
  "mccoy_rura_pethe_prisoner_crew": 0.76,
  "mccoy_torpedo_crew": 0.60,
  "melora_wheelchair_crew": 0.78,
  "migleemo_crew": 0.84,
  "mudd_king_crew": 0.96,
  "neelix_nightless_crew": 0.80,
  "neelix_resistance_crew": 0.83,
  "obrien_conn_crew": 0.83,
  "pallra_vaatrik_crew": 0.91,
  "paris_machine_man_crew": 0.96,
  "picard_bridge_crew": 0.87,
  "picard_stranded_crew": 0.77,
  "pike_disfigured_crew": 0.90,
  "pike_rhapsody_crew": 0.84,
  "q_ultimate_test_crew": 0.85,
  "quark_people_person_crew": 0.76,
  "reed_pickup_crew": 0.85,
  "riker_caveman_crew": 0.81,
  "rom_innovator_crew": 0.95,
  "seven_incommand_crew": 0.96,
  "seven_tsunkatse_crew": 0.89,
  "silik_crew": 0.85,
  "sphere_builder_degraded_crew": 0.50,
  "spock_campfire_crew": 0.91,
  "spock_giant_crew": 0.67,
  "sylvia_crew": 0.88,
  "temporal_agents_crew": 0.96,
  "toreth_crew": 0.96,
  "torres_injured_crew": 0.60,
  "torres_warship_crew": 0.76,
  "tosk_crew": 0.85,
  "tpol_interrogated_terran_crew": 0.95,
  "tpol_meditative_crew": 0.74,
  "troi_paxan_entity_crew": 0.91,
  "tucker_dawn_crew": 0.72,
  "tucker_offduty_crew": 0.82,
  "tucker_pickup_game_crew": 0.94,
  "tucker_rescuer_crew": 0.70,
  "tuvok_stranded_crew": 0.87,
  "vadic_captain_crew": 0.84,
  "wesley_blue_boy_crew": 0.96,
  "wildman_future_crew": 0.67,
  "william_boimler_captain_crew": 0.65,
  "worf_assimilated_crew": 0.79,
  "zhokaan_crew": 0.79,
}


# Physical height in group scenes, with extra clearance for deployed arms.
DEVICE_HEIGHTS = {
  "agimus_crew": 80, "agimus_victorious_crew": 65,
  "peanut_hamper_ensign_crew": 80, "peanut_hamper_primal_crew": 80,
}


def portrait_target(key, height, *, foil=False):
  if key in DEVICE_HEIGHTS:
    return round(height * DEVICE_HEIGHTS[key] / 120)
  if key == "moopsy_crew":
    return round(height * VARIANTS[key] / 176)
  if key == "tribble_captain_crew":
    return round(height * .8)
  if key in {"borg_queen_la_sirena_crew", "ransom_power_crew"}:
    return round(height * .76)
  if (not foil or key == "torres_injured_crew") and key in POSE_SCALE:
    return round(height * POSE_SCALE[key])
  return None


def hovering(key):
  return family(key) in {"AGIMUS", "Badgey", "Goodgey"} or key in {
    "ransom_power_crew", "borg_queen_la_sirena_crew", "melora_floating_crew", "nomad_crew", "peanut_hamper_ensign_crew", "peanut_hamper_primal_crew",
    "cytherian_envoy_crew", "dsc_burnham_red_angel_crew", "dsc_gburnham_angel_crew",
    "ephraim_dot_crew", "kukulkan_crew", "oconnor_ascended_crew", "pahvan_crew",
    "troi_night_terrors_crew", "xindi_aquatic_crew", "mariner_exoarchaeologist_crew"
  }


def standing_height(key, image):
  if key == "moopsy_crew":
    return VARIANTS[key]
  if key in DEVICE_HEIGHTS:
    return DEVICE_HEIGHTS[key]
  height = VARIANTS.get(key, HEIGHTS.get(family(key), 176))
  if key in POSE_SCALE:
    return round(height * POSE_SCALE[key])
  # Troi floats at full humanoid scale. Only the ground offset changes.
  if key == "troi_night_terrors_crew":
    return height
  if hovering(key) or image.width > image.height * .87:
    return None
  return height


def lineup_scale(keys, images, width, height):
  """Fit a cast together. Allow some headroom for tall characters and wider stances."""
  targets = [standing_height(k, image) if k else None for k, image in zip(keys, images)]
  reference = max(183, *(v or 0 for v in targets))
  scale = height / reference
  for target, image in zip(targets, images):
    if target:
      scale = min(scale, max(.88 * height / reference, width * image.height / (target * image.width)))
  sizes = [round(v * scale) if v else None for v in targets]
  for i, key in enumerate(keys):
    if key == "tribble_captain_crew":
      sizes[i] = round(.8 * min(sizes[i], width * images[i].height / images[i].width))
    elif key in {"borg_queen_la_sirena_crew", "ransom_power_crew"}:
      sizes[i] = round(height * .76)
  return sizes
