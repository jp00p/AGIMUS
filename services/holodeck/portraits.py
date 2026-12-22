"""Original-series character portraits for the unowned collection grid."""
from services.holodeck.catalog import CARDS, FAMILIES, RARITIES, name

# Prefer the original series before rarity. The selected symbol breaks ties
# between equally common costumes. Single-variant characters need no override.
PORTRAITS = {
  "AGIMUS": "agimus_crew",  # LDX • AGIMUS
  "Adira": "dsc_adira_tal_new_crew",  # DSC • Adira Tal
  "Airiam": "dsc_airiam_ltcmdr_crew",  # DSC • Lt. Commander Airiam
  "Alandra": "alandra_laforge_crew",  # PIC • Alandra La Forge
  "Alexander": "alexander_kmtar_crew",  # TNG • K'mtar
  "Amanda Grayson": "amanda_grayson_stiv_crew",  # TOS • Amanda Grayson
  "Amanda Rogers": "rogers_amanda_crew",  # TNG • Amanda Rogers
  "Annorax": "annorax_beloved_crew",  # VOY • Beloved Annorax
  "April": "april_commodore_crew",  # TAS • Commodore Robert April
  "Archer": "archer_away_team_crew",  # ENT • Away Team Archer
  "Arex": "arex_acting_captain_crew",  # TAS • Acting Captain Arex
  "Ash Tyler": "dsc_tyler_lt_crew",  # DSC • Lt. Ash Tyler
  "Axum": "axum_crew",  # VOY • Axum
  "Badgey": "badgey_crew",  # LDX • Badgey
  "Barclay": "barclay_firstcontact_crew",  # TNG • First Contact Barclay
  "Barrows": "barrows_yeoman_crew",  # TOS • Yeoman Barrows
  "Batel": "batel_away_team_crew",  # SNW • Away Team Batel
  "Benjamin Sisko": "sisko_postfirstcontact_crew",  # DS9 • Captain Sisko
  "Beverly Crusher": "crusher_first_contact_crew",  # TNG • Dr. Crusher
  "Billups": "billups_chief_crew",  # LDX • Chief Andy Billups
  "Boimler": "boimler_ensign_crew",  # LDX • Ensign Boimler
  "Booker": "dsc_booker_lt_crew",  # DSC • Lt. Booker
  "Borg Queen": "borg_queen_crew",  # PIC • Borg Queen
  "Brahms": "brahms_leah_crew",  # TNG • Leah Brahms
  "Braxton": "braxton_captain_crew",  # VOY • Captain Braxton
  "Brunt": "brunt_nagus_crew",  # DS9 • Acting Nagus Brunt
  "C. Dax": "dax_curzon_batleth_crew",  # LDX • Bat'leth Curzon
  "Caleb": "caleb_mir_ensign_crew",  # SFA • Cadet Mir
  "Chakotay": "chakotay_starfleet_crew",  # VOY • Commander Chakotay
  "Chapel": "chapel_ensign_crew",  # TOS • Ensign Chapel
  "Chekov": "chekov_ensign_crew",  # TOS • Ensign Chekov
  "Cochrane": "cochrane_firstcontact_crew",  # TNG • Phoenix Cochrane
  "Craft": "dsc_craft_crew",  # DSC • Stranded Craft
  "Culber": "dsc_culber_doctor_crew",  # DSC • Dr. Hugh Culber
  "Dahj": "dahj_on_the_run_crew",  # PIC • Dahj On The Run
  "Damar": "damar_glinn_crew",  # DS9 • Glinn Damar
  "Daniels": "daniels_disguised_crew",  # ENT • Disguised Daniels
  "Darvin": "darvin_arne_crew",  # TOS • Arne Darvin
  "Data": "data_tng_crew",  # TNG • Lt. Commander Data
  "Deanna Troi": "troi_casualgray_crew",  # TNG • Counselor Troi
  "Detmer": "dsc_detmer_keyla_crew",  # DSC • Keyla Detmer
  "Dolim": "dolim_crew",  # ENT • Commander Dolim
  "Dr. Taylor": "gillian_taylor_crew",  # TOS • Dr. Gillian Taylor
  "Dukat": "dukat_dominion_crew",  # DS9 • Dominion Dukat
  "Eddington": "eddington_michael_crew",  # DS9 • Lt. Commander Michael Eddington
  "Elim Garak": "garak_curious_crew",  # DS9 • Curious Garak
  "Elnor": "elnor_crew",  # PIC • Elnor
  "Ezri Dax": "dax_ezri_returning_crew",  # DS9 • Returning Ezri Dax
  "Founder": "femalechangeling_crew",  # DS9 • Changeleader
  "Freeman": "freeman_captain_crew",  # LDX • Captain Carol Freeman
  "Gabrielle Burnham": "dsc_gburnham_qowat_milat_crew",  # DSC • Qowat Milat G. Burnham
  "Garrett": "garrett_captain_crew",  # TNG • Captain Rachel Garrett
  "Georgiou": "dsc_georgiou_rifle_crew",  # DSC • Armed Philippa Georgiou
  "Gowron": "gowron_kdf_crew",  # TNG • KDF Gowron
  "Gray": "dsc_gray_crew",  # DSC • Gray
  "Guinan": "guinan_bartender_crew",  # TNG • Bartender Guinan
  "Hamper": "peanut_hamper_ensign_crew",  # LDX • Ensign Peanut Hamper
  "Hemmer": "hemmer_chief_crew",  # SNW • Chief Engineer Hemmer
  "Homn": "homn_crew",  # TNG • Mr. Homn
  "Hugh": "hugh_drone_crew",  # TNG • Hugh
  "Icheb": "icheb_crew",  # VOY • Icheb
  "Ilia": "ilia_lt_crew",  # TOS • Lt. Ilia
  "Jack Crusher": "crusher_j_rogue_crew",  # PIC • Rogue Jack Crusher
  "Jadzia Dax": "dax_jadzia_lieutenant_s1_crew",  # DS9 • Lt. Jadzia Dax
  "Jake": "jake_reflective_crew",  # DS9 • Reflective Jake Sisko
  "James T. Kirk": "kirk_tos_yellow_crew",  # TOS • Captain Kirk
  "Jean-Luc Picard": "picard_captain_crew",  # TNG • Enterprise-D Picard
  "Jennifer": "jennifersisko_crew",  # DS9 • Jennifer Sisko
  "Joseph": "preacher_joseph_crew",  # DS9 • The Preacher
  "Julian Bashir": "bashir_s1_cmo_crew",  # DS9 • CMO Bashir
  "Jurati": "jurati_doctor_crew",  # PIC • Dr. Agnes Jurati
  "K'Ehleyr": "kehleyr_ambassador_crew",  # TNG • Ambassador K'Ehleyr
  "Kamala": "kamala_betrothed_crew",  # TNG • Betrothed Kamala
  "Kang": "kang_tos_crew",  # TOS • Commander Kang
  "Kathryn Janeway": "janeway_coffee_crew",  # VOY • Captain Janeway
  "Kayshon": "kayshon_ltjg_crew",  # LDX • Lt. JG Kayshon
  "Keiko": "keiko_gardener_crew",  # TNG • Gardener Keiko
  "Keras": "keras_crew",  # TOS • Commander Keras
  "Kes": "kes_nurse_crew",  # VOY • Nurse Kes
  "Khan": "khan_young_crew",  # TOS • Young Khan
  "Kim": "kim_ensign_crew",  # VOY • Ensign Kim
  "Kira Nerys": "kira_major_shorthair_crew",  # DS9 • Major Kira
  "Koloth": "koloth_crew",  # TOS • Koloth
  "Kor": "kor_tos_crew",  # TOS • Commander Kor
  "Korby": "korby_roger_crew",  # TOS • Dr. Roger Korby
  "Kurn": "kurn_captain_crew",  # TNG • Captain Kurn
  "Kyheem": "kyheem_steward_crew",  # DSC • Steward Kyheem
  "Kyle": "kyle_transporter_chief_crew",  # TOS • Transporter Chief Kyle
  "L'Rell": "dsc_lrell_bow_crew",  # DSC • L'Rell
  "La Forge": "laforge_lieutenant_crew",  # TNG • Chief Engineer La Forge
  "La'an": "laan_dress_uniform_crew",  # SNW • Dress Uniform La'an
  "Landry": "dsc_landry_commander_crew",  # DSC • Commander Ellen Landry
  "Laris": "laris_investigator_crew",  # PIC • Investigator Laris
  "Larkin": "dsc_larkin_crew",  # DSC • Edward Larkin
  "Leeta": "leeta_dabogirl_crew",  # DS9 • Dabo Girl Leeta
  "Lefler": "lefler_crew",  # TNG • Ensign Robin Lefler
  "Leland": "dsc_leland_sec31_crew",  # DSC • Covert Operative Leland
  "Lily": "lily_sloane_crew",  # TNG • Lily Sloane
  "Linus": "dsc_linus_crew",  # DSC • Linus
  "Locarno": "locarno_nicholas_crew",  # TNG • Cadet First Class Locarno
  "Lorca": "dsc_lorca_stance_crew",  # DSC • Captain Lorca
  "Lore": "lore_original_crew",  # TNG • Lore
  "Lwaxana Troi": "troi_lwaxana_tng_crew",  # TNG • Lwaxana Troi
  "M'Benga": "mbenga_doctor_crew",  # SNW • Doctor M'Benga
  "Ma'ah": "maah_captain_crew",  # LDX • Captain Ma'ah
  "Maddox": "maddox_commander_crew",  # TNG • Commander Maddox
  "Mariner": "mariner_ensign_crew",  # LDX • Ensign Mariner
  "Marlena": "marlena_moreau_mirror_crew",  # TOS • Mirror Marlena Moreau
  "Martok": "martok_general_crew",  # DS9 • General Martok
  "Mayweather": "mayweather_ensign_crew",  # ENT • Ensign Mayweather
  "McCoy": "mccoy_doctor_crew",  # TOS • Dr. 'Bones' McCoy
  "Melora": "melora_floating_crew",  # DS9 • Ensign Pazlar
  "Michael Burnham": "dsc_burnham_first_officer_crew",  # DSC • First Officer Burnham
  "Miles O'Brien": "obrien_conn_crew",  # TNG • O'Brien at the Conn
  "Minuet": "minuet_crew",  # TNG • Minuet
  "Miss Q": "miss_q_crew",  # VOY • Miss Q
  "Morn": "morn_crew",  # DS9 • Morn
  "Mudd": "mudd_tos_crew",  # TOS • Harry Mudd
  "Narissa": "narissa_rizzo_crew",  # PIC • Lt. Rizzo
  "Neelix": "neelix_chef_crew",  # VOY • Chef Neelix
  "Nevesa": "nevesa_crew",  # TOS • Commander Nevesa
  "Nog": "nog_teenager_crew",  # DS9 • Teenager Nog
  "Number One": "number_one_away_crew",  # TOS • Away Team Number One
  "Odo": "odo_constable_crew",  # DS9 • Constable Odo
  "Ogawa": "ogawa_ensign_crew",  # TNG • Ensign Ogawa
  "Oh": "oh_general_crew",  # PIC • General Oh
  "Ortegas": "ortegas_lt_crew",  # SNW • Lt. Commander Ortegas
  "Owosekun": "dsc_owosekun_honored_crew",  # DSC • Honored Owosekun
  "Pelia": "pelia_chief_engineer_crew",  # SNW • Chief Engineer Pelia
  "Phlox": "phlox_samples_crew",  # ENT • Dr. Phlox
  "Pike": "pike_captain_crew",  # TOS • Captain Pike
  "Po": "dsc_po_runaway_crew",  # DSC • Runaway Po
  "Pollard": "pollard_tracy_crew",  # DSC • Dr. Pollard
  "Pulaski": "pulaski_doctor_crew",  # TNG • CMO Pulaski
  "Q": "q_human_crew",  # TNG • Human Q
  "Quark": "quark_people_person_crew",  # DS9 • People Person Quark
  "Quinn": "quinn_crew",  # VOY • Quinn
  "Raffi": "raffi_lieutenant_crew",  # PIC • Lt. Commander Raffaela Musiker
  "Rand": "rand_yeoman_crew",  # TOS • Yeoman Rand
  "Ransom": "ransom_commander_crew",  # LDX • Commander Ransom
  "Rayner": "rayner_captain_crew",  # DSC • Captain Rayner
  "Reed": "reed_sniper_crew",  # ENT • Sniper Reed
  "Reno": "dsc_jett_reno_crew",  # DSC • Jett Reno
  "Rhys": "rhys_evsuit_crew",  # DSC • EV Suit Rhys
  "Rios": "rios_cristobal_crew",  # PIC • Cristóbal Rios
  "Ro": "ro_ensign_crew",  # TNG • Ensign Ro
  "Rom": "rom_technician_crew",  # DS9 • Technician Rom
  "Rutherford": "rutherford_ensign_crew",  # LDX • Ensign Rutherford
  "Sahil": "sahil_lieutenant_crew",  # DSC • Lieutenant Sahil
  "Sam Kirk": "sam_kirk_lt_crew",  # SNW • Lt. Sam Kirk
  "Sarek": "sarek_dignitary_crew",  # TOS • Dignitary Sarek
  "Saru": "dsc_saru_scanner_crew",  # DSC • First Officer Saru
  "Sato": "sato_ensign_crew",  # ENT • Ensign Sato
  "Scotty": "scott_chief_engineer_crew",  # TOS • Chief Engineer Scott
  "Sela": "sela_co_crew",  # TNG • Commander Sela
  "Seska": "seska_seskastarfleet_crew",  # VOY • Ensign Seska
  "Seven": "seven_bluegreyshoulders_crew",  # VOY • Seven of Nine
  "Shaw": "shaw_captain_crew",  # PIC • Captain Shaw
  "Shaxs": "shaxs_lt_crew",  # LDX • Lt. Shaxs
  "Shelby": "shelby_commander_crew",  # TNG • Commander Shelby
  "Shran": "shran_expedition_crew",  # ENT • Expedition Shran
  "Sidney": "sidney_laforge_crew",  # PIC • Sidney La Forge
  "Silik": "silik_crew",  # ENT • Silik
  "Siranna": "dsc_siranna_crew",  # DSC • Siranna
  "Sito": "jaxa_cadet_crew",  # TNG • Cadet Sito Jaxa
  "Solok": "solok_captain_crew",  # DS9 • Captain Solok
  "Sonya": "sonya_gomez_ensign_crew",  # TNG • Ensign Sonya Gomez
  "Soval": "soval_crew",  # ENT • Ambassador Soval
  "Spock": "spock_commander_crew",  # TOS • Commander Spock
  "Stamets": "dsc_stamets_tactical_crew",  # DSC • Tactical Stamets
  "Sulu": "sulu_lieutenant_crew",  # TOS • Lt. Sulu
  "T'Ana": "dr_tana_crew",  # LDX • Dr. T'Ana
  "T'Lyn": "tlyn_heightened_crew",  # LDX • Emotionally Heightened T'Lyn
  "T'Pol": "tpol_subcommander_crew",  # ENT • Subcommander T'Pol
  "T'Pring": "tpring_crew",  # TOS • T'Pring
  "Tasha Yar": "yar_tng_crew",  # TNG • Lt. Tasha Yar
  "Tendi": "tendi_ensign_crew",  # LDX • Ensign Tendi
  "The Doctor": "emh_mk1_crew",  # VOY • Emergency Medical Holoprogram Mk.1
  "The Keeper": "talosian_keeper_crew",  # TOS • The Keeper
  "Tilly": "dsc_tilly_cadet_crew",  # DSC • Cadet Sylvia Tilly
  "Tom Paris": "paris_delta_crew",  # VOY • Delta Flyer Paris
  "Torres": "torres_chief_engineer_crew",  # VOY • Chief Engineer Torres
  "Trelane": "trelane_crew",  # TOS • Trelane
  "Trip": "tucker_commander_crew",  # ENT • Commander Tucker
  "Tuvok": "tuvok_rifle_crew",  # VOY • Security Chief Tuvok
  "Uhura": "uhura_lt_yellow_crew",  # TOS • Lt. Uhura
  "Vadic": "vadic_crew",  # PIC • Vadic
  "Vash": "vash_explorer_crew",  # TNG • Expedition Vash
  "Vic": "vic_mirror_crew",  # DS9 • Mirror Vic Fontaine
  "Vina": "vina_rigel_crew",  # TOS • Rigel VII Vina
  "Wesley": "wesley_acting_ensign_crew",  # TNG • Acting Ensign Crusher
  "West": "west_colonel_crew",  # TOS • Colonel West
  "Weyoun": "weyoun_mulkahey_crew",  # DS9 • Kevin Mulkahey
  "William Riker": "riker_s2_commander_crew",  # TNG • Commander Riker
  "Winn": "winn_vedek_crew",  # DS9 • Vedek Winn Adami
  "Worf": "worf_security_chief_crew",  # TNG • Security Chief Worf
  "Yates": "yates_captain_crew",  # DS9 • Captain Kasidy Yates
  "Zimmerman": "zimmerman_lewis_crew",  # VOY • Lewis Zimmerman
}


def default_portrait(group):
  members = FAMILIES[group]
  preferred = PORTRAITS.get(group)
  if preferred not in members:
    preferred = None
  origin = CARDS[preferred]["series"] if preferred else None

  def rank(key):
    card = CARDS[key]
    return (card["series"] != origin, RARITIES.index(card["rarity"]),
            key != preferred, name(key).casefold(), key)

  return min(members, key=rank)
