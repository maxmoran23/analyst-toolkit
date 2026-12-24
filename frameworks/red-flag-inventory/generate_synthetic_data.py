"""
Seeded synthetic-population generator for the red-flag inventory framework.

LATENT-TRUTH DESIGN. The generator owns a hidden catalog of red-flag CONCEPTS. A
concept is a tuple of slot values — (typology, actor, behaviour, qualifier, parameter)
— and that tuple, not any piece of text, is the concept's identity. Text is produced
only by a separate PARAPHRASE LAYER that renders a tuple through alternative surface
phrasings, sentence templates, optional hedging context and (for parameters) different
illustrative numbers. Every candidate therefore knows which latent concept it came
from, and "is this concept already in the inventory?" is answered by tuple membership,
never by comparing strings.

This file does not import the engine, its lexicon or its thresholds. The surface
phrasings below were written as natural alternatives a publication might use; many of
them are deliberately outside any compact synonym table, so the share of genuine
variants a lexical matcher fails to recognise is a measured cost, not an assumption.

What it writes (``--out DIR``):
  inventory.json      the starting red-flag inventory (engine input format)
  candidates.json     one intake of extracted candidates, each with quote + source text
  horizon-scans.json  three successive regulatory-horizon scans (second engine mode)
  truth.json          the latent labels for every candidate and every horizon item

Planted hard cases for the positive class (concept NOT in the inventory):
  novel_decisive_word       an inventory sentence with one decisive word flipped
  novel_role_reversal       same words, roles reversed (bag-of-words identical)
  novel_decisive_threshold  an inventory sentence with the threshold or unit changed
  novel_shared_vocabulary   one slot replaced, every other word identical
  novel_clause_changed      a threshold clause added to, or removed from, a known flag
  novel_same_typology       same typology, actor and qualifier — different behaviour
  novel_plain               an unrelated new concept

Planted unverifiable quotes (must all be rejected): altered word, altered number,
dropped word, truncated-and-rejoined, paraphrased, absent from the cited source.

All issuers, publications, firms and text are fictional. No real regulator, advisory
or enforcement action is represented. Same seed -> identical output.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
from collections import namedtuple

Concept = namedtuple("Concept", "typology actor behavior qualifier param")
Rendering = namedtuple("Rendering", "template a b q p scaffold prefix suffix")

# ---- fictional issuers (invented jurisdictions, following the pillar's convention) ----
ISSUERS = [
    ("NFIU", "Norvenia Financial Intelligence Unit", "Norvenia"),
    ("MBSA", "Meridonia Banking Supervisory Authority", "Meridonia"),
    ("TSC", "Thalassia Securities Commission", "Thalassia"),
    ("VOSI", "Vestmarland Office of Sanctions Implementation", "Vestmarland"),
    ("SPA", "Solvennia Prudential Authority", "Solvennia"),
    ("ABTF", "Arbequia Basin Task Force on Illicit Finance", "Arbequia"),
    ("QMA", "Quellara Monetary Authority", "Quellara"),
    ("DFCU", "Dravellia Financial Crimes Unit", "Dravellia"),
]
PUBLICATION_KINDS = ["Advisory", "Typology Report", "Guidance Note", "Supervisory Bulletin",
                     "Sector Risk Assessment"]

# ---- the latent grammar ------------------------------------------------------------------
# Every slot value lists alternative SURFACES. Distinct values never share a surface.
ACTORS = {
    "customer": ["a customer", "the customer", "a client", "an account holder"],
    "employee": ["an employee", "the employee", "a staff member", "a bank officer"],
    "business": ["a business customer", "a corporate client", "a commercial account holder",
                 "a company holding an account"],
    "new_customer": ["a new customer", "a newly onboarded client", "a recently opened relationship"],
    "elderly": ["an elderly customer", "an older account holder", "a customer of advanced age"],
    "pep": ["a politically exposed person", "a senior public official", "a PEP"],
    "charity": ["a charity", "a non-profit organisation", "a charitable foundation"],
    "msb": ["a money services business", "a remittance provider", "a money transmitter"],
    "shell": ["a recently formed company", "a newly incorporated entity",
              "a company registered in recent months"],
    "third_party": ["an unrelated third party", "an outside party with no link to the account holder",
                    "a person unconnected to the customer"],
    "agent": ["an agent acting under a power of attorney",
              "a representative holding a power of attorney",
              "an attorney-in-fact for the account holder"],
}

# behaviour: {"vp": verb phrases (third person), "np": noun phrases}, index-aligned.
TYPOLOGIES = {
    "structuring": {
        "label": "Structuring and cash placement",
        "actors": ["customer", "business", "new_customer", "elderly", "agent"],
        "behaviors": {
            "cash_deposit": {
                "vp": ["makes cash deposits", "deposits cash", "pays in currency"],
                "np": ["cash deposits", "deposits of cash", "currency pay-ins"]},
            "cash_withdrawal": {
                "vp": ["makes cash withdrawals", "withdraws cash", "takes out currency"],
                "np": ["cash withdrawals", "withdrawals of cash", "currency pay-outs"]},
            "instruments": {
                "vp": ["purchases monetary instruments", "buys money orders or cashier's cheques",
                       "acquires bearer negotiable instruments"],
                "np": ["purchases of monetary instruments", "money order or cashier's cheque purchases",
                       "acquisitions of bearer negotiable instruments"]},
            "notes_up": {
                "vp": ["exchanges small-denomination notes for large-denomination notes",
                       "swaps low-value banknotes for high-value banknotes",
                       "trades small bills for large bills"],
                "np": ["exchanges of small-denomination notes for large-denomination notes",
                       "swaps of low-value banknotes for high-value banknotes",
                       "trades of small bills for large bills"]},
            "notes_down": {
                "vp": ["exchanges large-denomination notes for small-denomination notes",
                       "swaps high-value banknotes for low-value banknotes",
                       "trades large bills for small bills"],
                "np": ["exchanges of large-denomination notes for small-denomination notes",
                       "swaps of high-value banknotes for low-value banknotes",
                       "trades of large bills for small bills"]},
        },
    },
    "layering": {
        "label": "Rapid movement of funds and layering",
        "actors": ["customer", "business", "new_customer", "shell", "msb"],
        "behaviors": {
            "wires_out": {
                "vp": ["sends wire transfers", "sends international wires",
                       "originates cross-border payments"],
                "np": ["outgoing wire transfers", "outbound international wires",
                       "originated cross-border payments"]},
            "wires_in": {
                "vp": ["receives wire transfers", "receives international wires",
                       "receives cross-border payments"],
                "np": ["incoming wire transfers", "inbound international wires",
                       "received cross-border payments"]},
            "related_accounts": {
                "vp": ["moves funds between related accounts", "shifts balances among linked accounts",
                       "transfers money across connected accounts"],
                "np": ["movements of funds between related accounts",
                       "shifting of balances among linked accounts",
                       "transfers of money across connected accounts"]},
            "pass_through": {
                "vp": ["passes funds through the account leaving a minimal balance",
                       "uses the account as a \u201cpass-through\u201d with little balance retained",
                       "empties the account soon after each credit"],
                "np": ["pass-through of funds leaving a minimal balance",
                       "use of the account as a \u201cpass-through\u201d with little balance retained",
                       "emptying of the account soon after each credit"]},
            "early_repayment": {
                "vp": ["repays a loan early", "settles a credit facility ahead of schedule",
                       "pays off borrowing well before maturity"],
                "np": ["early repayment of a loan", "settlement of a credit facility ahead of schedule",
                       "pay-off of borrowing well before maturity"]},
        },
    },
    "trade": {
        "label": "Trade-based money laundering",
        "actors": ["business", "shell", "agent"],
        "behaviors": {
            "over_invoice": {
                "vp": ["over-invoices goods", "overstates the invoiced value of goods",
                       "invoices shipments above market value"],
                "np": ["over-invoicing of goods", "overstatement of the invoiced value of goods",
                       "invoicing of shipments above market value"]},
            "under_invoice": {
                "vp": ["under-invoices goods", "understates the invoiced value of goods",
                       "invoices shipments below market value"],
                "np": ["under-invoicing of goods", "understatement of the invoiced value of goods",
                       "invoicing of shipments below market value"]},
            "multiple_invoice": {
                "vp": ["issues more than one invoice for the same shipment",
                       "bills the same consignment more than once",
                       "presents duplicate invoices for a single shipment"],
                "np": ["issuance of more than one invoice for the same shipment",
                       "billing of the same consignment more than once",
                       "presentation of duplicate invoices for a single shipment"]},
            "misdescription": {
                "vp": ["misdescribes the goods shipped", "declares goods that differ from those shipped",
                       "provides shipping documents that do not match the goods"],
                "np": ["misdescription of the goods shipped",
                       "declaration of goods that differ from those shipped",
                       "provision of shipping documents that do not match the goods"]},
            "credit_amendment": {
                "vp": ["requests repeated amendments to a letter of credit",
                       "repeatedly changes the terms of a letter of credit",
                       "seeks frequent extensions of a documentary credit"],
                "np": ["repeated amendments to a letter of credit",
                       "repeated changes to the terms of a letter of credit",
                       "frequent extensions of a documentary credit"]},
            "phantom_shipment": {
                "vp": ["pays for goods that are never shipped",
                       "settles invoices with no corresponding shipment",
                       "remits funds for cargo that does not exist"],
                "np": ["payment for goods that are never shipped",
                       "settlement of invoices with no corresponding shipment",
                       "remittance of funds for cargo that does not exist"]},
        },
    },
    "mule": {
        "label": "Money mule activity and account misuse",
        "actors": ["customer", "new_customer", "elderly"],
        "behaviors": {
            "many_small_credits": {
                "vp": ["receives numerous small payments from unrelated senders",
                       "is credited with many low-value transfers from unconnected payers",
                       "collects frequent minor deposits from strangers"],
                "np": ["receipt of numerous small payments from unrelated senders",
                       "crediting of many low-value transfers from unconnected payers",
                       "collection of frequent minor deposits from strangers"]},
            "opens_accounts": {
                "vp": ["opens several accounts", "opens a number of accounts", "opens multiple accounts"],
                "np": ["opening of several accounts", "opening of a number of accounts",
                       "opening of multiple accounts"]},
            "closes_accounts": {
                "vp": ["closes several accounts", "closes a number of accounts",
                       "closes multiple accounts"],
                "np": ["closing of several accounts", "closing of a number of accounts",
                       "closing of multiple accounts"]},
            "contact_change": {
                "vp": ["changes the registered phone number and email address",
                       "updates contact details on the account",
                       "replaces the mobile number and email held on file"],
                "np": ["change of the registered phone number and email address",
                       "update of contact details on the account",
                       "replacement of the mobile number and email held on file"]},
            "many_devices": {
                "vp": ["accesses online banking from many different devices",
                       "logs in to digital channels from numerous handsets",
                       "uses a large number of devices to reach the account"],
                "np": ["access to online banking from many different devices",
                       "log-ins to digital channels from numerous handsets",
                       "use of a large number of devices to reach the account"]},
            "onward_forwarding": {
                "vp": ["forwards received funds to third parties",
                       "passes incoming money on to other people",
                       "relays credited amounts to unconnected recipients"],
                "np": ["forwarding of received funds to third parties",
                       "passing of incoming money on to other people",
                       "relaying of credited amounts to unconnected recipients"]},
        },
    },
    "virtual_assets": {
        "label": "Virtual assets",
        "actors": ["customer", "business", "new_customer", "msb"],
        "behaviors": {
            "fiat_to_va": {
                "vp": ["converts fiat currency into virtual assets", "exchanges fiat funds for cryptoassets",
                       "moves bank balances into virtual currency"],
                "np": ["conversion of fiat currency into virtual assets",
                       "exchange of fiat funds for cryptoassets",
                       "movement of bank balances into virtual currency"]},
            "va_to_fiat": {
                "vp": ["converts virtual assets into fiat currency", "exchanges cryptoassets for fiat funds",
                       "moves virtual currency into bank balances"],
                "np": ["conversion of virtual assets into fiat currency",
                       "exchange of cryptoassets for fiat funds",
                       "movement of virtual currency into bank balances"]},
            "mixer": {
                "vp": ["routes virtual assets through a mixing service",
                       "sends cryptoassets through a tumbler",
                       "passes virtual currency through an anonymity-enhancing service"],
                "np": ["routing of virtual assets through a mixing service",
                       "sending of cryptoassets through a tumbler",
                       "passing of virtual currency through an anonymity-enhancing service"]},
            "to_unhosted": {
                "vp": ["moves virtual assets to unhosted wallets",
                       "shifts cryptoassets to self-custodied addresses",
                       "transfers virtual currency to private wallets"],
                "np": ["movement of virtual assets to unhosted wallets",
                       "shifting of cryptoassets to self-custodied addresses",
                       "transfer of virtual currency to private wallets"]},
            "from_unhosted": {
                "vp": ["moves virtual assets from unhosted wallets",
                       "shifts cryptoassets from self-custodied addresses",
                       "transfers virtual currency from private wallets"],
                "np": ["movement of virtual assets from unhosted wallets",
                       "shifting of cryptoassets from self-custodied addresses",
                       "transfer of virtual currency from private wallets"]},
            "chain_hopping": {
                "vp": ["swaps between several virtual assets in quick succession",
                       "hops across multiple blockchains through bridges",
                       "converts repeatedly from one cryptoasset to another"],
                "np": ["swapping between several virtual assets in quick succession",
                       "hopping across multiple blockchains through bridges",
                       "repeated conversion from one cryptoasset to another"]},
        },
    },
    "sanctions": {
        "label": "Sanctions evasion",
        "actors": ["business", "shell", "msb", "third_party"],
        "behaviors": {
            "stripping": {
                "vp": ["omits originator information from payment messages",
                       "removes sender details from payment instructions",
                       "strips ordering-party data from wire messages"],
                "np": ["omission of originator information from payment messages",
                       "removal of sender details from payment instructions",
                       "stripping of ordering-party data from wire messages"]},
            "rerouting": {
                "vp": ["reroutes payments through intermediary jurisdictions",
                       "redirects transfers via third-country banks",
                       "diverts remittances through transit countries"],
                "np": ["rerouting of payments through intermediary jurisdictions",
                       "redirection of transfers via third-country banks",
                       "diversion of remittances through transit countries"]},
            "resubmission": {
                "vp": ["resubmits a rejected payment with altered details",
                       "sends a blocked transfer again with changed particulars",
                       "re-presents a refused payment after editing its fields"],
                "np": ["resubmission of a rejected payment with altered details",
                       "re-sending of a blocked transfer with changed particulars",
                       "re-presentation of a refused payment after editing its fields"]},
            "dual_use": {
                "vp": ["purchases dual-use goods", "orders controlled-technology items",
                       "procures export-restricted equipment"],
                "np": ["purchases of dual-use goods", "orders of controlled-technology items",
                       "procurement of export-restricted equipment"]},
            "ownership_dilution": {
                "vp": ["restructures ownership so that a listed party holds just under 50 percent",
                       "reorganises shareholdings so a designated person keeps slightly below 50 percent",
                       "dilutes a sanctioned owner to marginally less than 50 percent"],
                "np": ["restructuring of ownership so that a listed party holds just under 50 percent",
                       "reorganisation of shareholdings so a designated person keeps slightly below 50 percent",
                       "dilution of a sanctioned owner to marginally less than 50 percent"]},
        },
    },
    "corruption": {
        "label": "Corruption and politically exposed persons",
        "actors": ["pep", "agent", "shell", "business"],
        "behaviors": {
            "consultancy_fees": {
                "vp": ["pays large consultancy fees", "remits substantial advisory charges",
                       "settles sizeable commission invoices"],
                "np": ["payment of large consultancy fees", "remittance of substantial advisory charges",
                       "settlement of sizeable commission invoices"]},
            "family_accounts": {
                "vp": ["channels funds through accounts held by family members",
                       "routes money via accounts of close relatives",
                       "uses relatives' accounts to move funds"],
                "np": ["channelling of funds through accounts held by family members",
                       "routing of money via accounts of close relatives",
                       "use of relatives' accounts to move funds"]},
            "luxury_goods": {
                "vp": ["purchases high-value luxury goods", "buys expensive jewellery, vehicles or art",
                       "acquires premium assets"],
                "np": ["purchases of high-value luxury goods",
                       "buying of expensive jewellery, vehicles or art",
                       "acquisition of premium assets"]},
            "buys_property": {
                "vp": ["buys real estate", "buys property", "buys land and buildings"],
                "np": ["purchases of real estate", "purchases of property",
                       "purchases of land and buildings"]},
            "sells_property": {
                "vp": ["sells real estate", "sells property", "sells land and buildings"],
                "np": ["sales of real estate", "sales of property", "sales of land and buildings"]},
        },
    },
    "exploitation": {
        "label": "Financial exploitation of vulnerable persons",
        "actors": ["elderly", "third_party", "agent", "customer"],
        "behaviors": {
            "new_signatory": {
                "vp": ["adds a new signatory to the account", "appoints an additional authorised user",
                       "grants another person access to the account"],
                "np": ["addition of a new signatory to the account",
                       "appointment of an additional authorised user",
                       "granting of account access to another person"]},
            "early_liquidation": {
                "vp": ["requests the early closure of term deposits",
                       "breaks fixed-term savings before maturity",
                       "liquidates long-held investments"],
                "np": ["early closure of term deposits", "breaking of fixed-term savings before maturity",
                       "liquidation of long-held investments"]},
            "wages_collected": {
                "vp": ["has salary credits collected by another person",
                       "has wages withdrawn by someone else",
                       "has pay removed from the account by a different individual"],
                "np": ["collection of salary credits by another person",
                       "withdrawal of wages by someone else",
                       "removal of pay from the account by a different individual"]},
            "lodging": {
                "vp": ["pays for multiple short-stay accommodation bookings",
                       "funds numerous hotel or rental reservations",
                       "covers repeated lodging charges"],
                "np": ["payment for multiple short-stay accommodation bookings",
                       "funding of numerous hotel or rental reservations",
                       "covering of repeated lodging charges"]},
        },
    },
    "fraud": {
        "label": "Fraud and payment diversion",
        "actors": ["customer", "business", "employee", "new_customer"],
        "behaviors": {
            "beneficiary_change": {
                "vp": ["changes the beneficiary account for a regular supplier payment",
                       "redirects a recurring vendor payment to a different account",
                       "amends the payee bank details of an established supplier"],
                "np": ["change of the beneficiary account for a regular supplier payment",
                       "redirection of a recurring vendor payment to a different account",
                       "amendment of the payee bank details of an established supplier"]},
            "refund_redirect": {
                "vp": ["requests refunds to a different payment instrument",
                       "asks for reimbursements to another card or account",
                       "seeks repayments onto an unrelated instrument"],
                "np": ["requests for refunds to a different payment instrument",
                       "requests for reimbursements to another card or account",
                       "repayments sought onto an unrelated instrument"]},
            "control_override": {
                "vp": ["overrides transaction monitoring holds",
                       "releases held payments without the required approval",
                       "bypasses dual-control checks"],
                "np": ["overriding of transaction monitoring holds",
                       "release of held payments without the required approval",
                       "bypassing of dual-control checks"]},
            "chargebacks": {
                "vp": ["generates an unusual volume of chargebacks",
                       "attracts a high rate of disputed card payments",
                       "triggers repeated payment reversals"],
                "np": ["an unusual volume of chargebacks", "a high rate of disputed card payments",
                       "repeated payment reversals"]},
        },
    },
    "front_business": {
        "label": "Cash-intensive businesses and front companies",
        "actors": ["business", "shell", "customer"],
        "behaviors": {
            "excess_turnover": {
                "vp": ["reports cash turnover far above comparable businesses",
                       "banks cash takings well beyond sector norms",
                       "declares currency receipts out of line with peers"],
                "np": ["cash turnover far above comparable businesses",
                       "cash takings well beyond sector norms",
                       "currency receipts out of line with peers"]},
            "no_expenses": {
                "vp": ["shows no payroll, rent or supplier payments",
                       "has no outgoings for staff, premises or stock",
                       "lacks the ordinary operating expenses of a trading business"],
                "np": ["absence of payroll, rent or supplier payments",
                       "no outgoings for staff, premises or stock",
                       "lack of the ordinary operating expenses of a trading business"]},
            "commingling": {
                "vp": ["commingles personal and business funds", "mixes private and company money",
                       "blends household and trading balances"],
                "np": ["commingling of personal and business funds", "mixing of private and company money",
                       "blending of household and trading balances"]},
        },
    },
    "terrorist_financing": {
        "label": "Terrorist financing and misuse of non-profit organisations",
        "actors": ["charity", "customer", "third_party"],
        "behaviors": {
            "small_remittances": {
                "vp": ["sends frequent low-value remittances", "makes repeated small transfers",
                       "remits minor sums on a regular basis"],
                "np": ["frequent low-value remittances", "repeated small transfers",
                       "remittance of minor sums on a regular basis"]},
            "personal_collections": {
                "vp": ["collects donations through personal accounts",
                       "gathers charitable contributions in an individual's account",
                       "receives fundraising proceeds outside the organisation's accounts"],
                "np": ["collection of donations through personal accounts",
                       "gathering of charitable contributions in an individual's account",
                       "receipt of fundraising proceeds outside the organisation's accounts"]},
            "conflict_zone_cash": {
                "vp": ["withdraws cash near a conflict zone",
                       "takes out currency close to an area of active hostilities",
                       "uses cash machines bordering a conflict-affected region"],
                "np": ["cash withdrawals near a conflict zone",
                       "currency taken out close to an area of active hostilities",
                       "use of cash machines bordering a conflict-affected region"]},
        },
    },
}

QUALIFIERS = {
    "below_threshold": ["in amounts just below the reporting threshold",
                        "in sums slightly under the reporting limit",
                        "at values kept beneath the declaration threshold"],
    "above_threshold": ["in amounts just above the reporting threshold",
                        "in sums slightly over the reporting limit",
                        "at values kept above the declaration threshold"],
    "no_purpose": ["with no apparent business purpose", "without an evident commercial rationale",
                   "lacking any clear economic reason"],
    "occupation": ["in a manner inconsistent with the customer\u2019s stated occupation",
                   "in a way that is out of line with the declared profession",
                   "on a scale that does not fit the employment recorded at onboarding"],
    "income": ["in amounts that exceed the customer\u2019s known income",
               "at levels beyond the declared income of the account holder",
               "in sums greater than documented earnings"],
    "flows_to": ["with funds flowing to high-risk jurisdictions",
                 "with money moving to countries rated as higher risk",
                 "with value passing to jurisdictions under increased monitoring"],
    "flows_from": ["with funds flowing from high-risk jurisdictions",
                   "with money moving from countries rated as higher risk",
                   "with value passing from jurisdictions under increased monitoring"],
    "before_closure": ["shortly before the account is closed", "immediately before account closure",
                       "just before the relationship is ended"],
    "after_closure": ["shortly after the account is closed", "immediately after account closure",
                      "just after the relationship is ended"],
    "domestic": ["involving domestic counterparties with no link to the customer",
                 "with local parties that have no connection to the account holder",
                 "with in-country payees unrelated to the client"],
    "foreign": ["involving foreign counterparties with no link to the customer",
                "with overseas parties that have no connection to the account holder",
                "with out-of-country payees unrelated to the client"],
    "several_branches": ["using several branches on the same day",
                         "across multiple branch locations within a single day",
                         "at a number of branches on one day"],
    "single_branch": ["using a single branch on the same day",
                      "at one branch location within a single day",
                      "at the same branch on one day"],
    "with_documents": ["with supporting documentation",
                       "with paperwork evidencing the underlying transaction",
                       "with records explaining the activity"],
    "without_documents": ["without supporting documentation",
                          "without paperwork evidencing the underlying transaction",
                          "without records explaining the activity"],
    "unrelated_accounts": ["through accounts held by unrelated individuals",
                           "via accounts belonging to unconnected persons",
                           "using accounts in the names of people with no link to the customer"],
    "immediate_withdrawal": ["followed by immediate withdrawal of the funds",
                             "with the money taken out straight afterwards",
                             "and then promptly withdrawn"],
    "personal_to_business": ["from personal accounts to business accounts",
                             "out of personal accounts and into business accounts",
                             "leaving personal accounts for business accounts"],
    "business_to_personal": ["from business accounts to personal accounts",
                             "out of business accounts and into personal accounts",
                             "leaving business accounts for personal accounts"],
    "undisclosed_principal": ["on behalf of an undisclosed principal",
                              "for a party whose identity is not disclosed",
                              "acting for someone the customer will not name"],
    "dormancy": ["after a long period of account dormancy",
                 "following months of inactivity on the account",
                 "once the account has been dormant for an extended time"],
    "source_of_funds": ["while refusing to explain the source of funds",
                        "while declining to say where the money came from",
                        "without accounting for the origin of the funds"],
    "source_of_wealth": ["while refusing to explain the source of wealth",
                         "while declining to say how the wealth was built",
                         "without accounting for the origin of the wealth"],
    "altered_id": ["using identification documents that appear altered",
                   "presenting identity papers that look tampered with",
                   "relying on ID that shows signs of modification"],
    "round_amounts": ["in round-number amounts", "in even, rounded sums",
                      "at values ending in several zeros"],
    "directed": ["while accompanied by a third party who directs the transaction",
                 "in the presence of another person who gives the instructions",
                 "with someone else at the counter telling the customer what to do"],
    "after_hours": ["outside normal business hours", "late at night or at weekends",
                    "at times when the business is closed"],
    "questioned": ["in a pattern that changes once the customer is questioned",
                   "with behaviour that shifts after staff make enquiries",
                   "in a way that alters as soon as questions are asked"],
    "secrecy": ["involving banks in secrecy jurisdictions",
                "with institutions located in opaque financial centres",
                "through lenders based in non-transparent jurisdictions"],
}

# parameters: an optional timing / threshold clause. "" means the concept has none.
PARAMS = {
    "window_hours": ["within 24 hours", "inside 48 hours", "in under 1 day"],
    "window_months": ["within 24 months", "inside 48 months", "in under 1 year"],
    "amount_high": ["each exceeding 10,000", "each above 10,000", "each greater than 9,500"],
    "amount_low": ["each exceeding 1,000", "each above 1,000", "each greater than 950"],
    "frequency_low": ["more than 3 times a month", "on at least 4 occasions each month",
                      "over three times monthly"],
    "frequency_high": ["more than 30 times a month", "on at least 40 occasions each month",
                       "over thirty times monthly"],
    "share_high": ["representing over 80 percent of account turnover",
                   "making up more than 80% of turnover",
                   "accounting for upwards of 75 percent of account activity"],
    "share_low": ["representing over 10 percent of account turnover",
                  "making up more than 10% of turnover",
                  "accounting for upwards of 15 percent of account activity"],
    "parties_few": ["involving 2 or more counterparties", "with at least 2 different counterparties",
                    "spread over 3 or more counterparties"],
    "parties_many": ["involving 20 or more counterparties", "with at least 20 different counterparties",
                     "spread over 30 or more counterparties"],
    "after_opening": ["within 30 days of account opening", "in the first month after onboarding",
                      "inside 4 weeks of the relationship starting"],
}

# Minimal pairs: two DISTINCT slot values whose surfaces are index-aligned and differ
# only in the decisive word(s). kind: word | reversal | threshold | unit.
PAIRS = [
    ("actor", "customer", "employee", "word"),
    ("behavior", "cash_deposit", "cash_withdrawal", "word"),
    ("behavior", "notes_up", "notes_down", "reversal"),
    ("behavior", "wires_out", "wires_in", "word"),
    ("behavior", "over_invoice", "under_invoice", "word"),
    ("behavior", "opens_accounts", "closes_accounts", "word"),
    ("behavior", "fiat_to_va", "va_to_fiat", "reversal"),
    ("behavior", "to_unhosted", "from_unhosted", "word"),
    ("behavior", "buys_property", "sells_property", "word"),
    ("qualifier", "below_threshold", "above_threshold", "word"),
    ("qualifier", "flows_to", "flows_from", "word"),
    ("qualifier", "before_closure", "after_closure", "word"),
    ("qualifier", "domestic", "foreign", "word"),
    ("qualifier", "several_branches", "single_branch", "word"),
    ("qualifier", "with_documents", "without_documents", "word"),
    ("qualifier", "personal_to_business", "business_to_personal", "reversal"),
    ("qualifier", "source_of_funds", "source_of_wealth", "word"),
    ("param", "window_hours", "window_months", "unit"),
    ("param", "amount_high", "amount_low", "threshold"),
    ("param", "frequency_low", "frequency_high", "threshold"),
    ("param", "share_high", "share_low", "threshold"),
    ("param", "parties_few", "parties_many", "threshold"),
]
PARTNER = {}
for _slot, _a, _b, _kind in PAIRS:
    PARTNER[(_slot, _a)] = (_b, _kind)
    PARTNER[(_slot, _b)] = (_a, _kind)

SCAFFOLDS = ["A pattern in which", "Instances where", "Activity in which", "Situations where",
             "Cases in which"]
PREFIXES = ["In several reviewed cases, ", "Supervisors have observed that ",
            "Reporting entities should be alert where ", "A recurring indicator is that "]
SUFFIXES = [", which may indicate layering", ", particularly where no explanation is offered",
            ", a pattern seen across more than one institution"]
N_TEMPLATES = 5

FILLERS = [
    "This publication is issued for information and does not create new obligations.",
    "Indicators should be read together and in the context of the wider relationship.",
    "No single indicator is conclusive evidence of illicit activity.",
    "The examples that follow are drawn from anonymised case reviews.",
    "Reporting entities are expected to calibrate their controls to their own risk profile.",
    "The list is not exhaustive and will be revised as new patterns emerge.",
    "Firms should document the reasoning behind any decision to escalate or to close a review.",
    "Staff in customer-facing roles are often the first to notice the behaviour described here.",
    "Where several indicators coincide, enhanced scrutiny is normally warranted.",
    "Feedback from reporting entities informed the selection of the indicators below.",
    "The observations cover the two most recent review cycles.",
    "Nothing in this section alters existing record-keeping requirements.",
]
SWAP_WORDS = ["frequent", "unusual", "regular", "external", "substantial", "occasional",
              "unexplained", "automated", "seasonal", "undeclared"]


def _self_check():
    """Label validity: distinct values never share a surface; pairs are aligned and differ."""
    for name, table in (("actor", ACTORS), ("qualifier", QUALIFIERS), ("param", PARAMS)):
        seen = {}
        for value, surfaces in table.items():
            for surface in surfaces:
                assert surface not in seen, (name, surface, value, seen.get(surface))
                seen[surface] = value
    seen = {}
    for typ in TYPOLOGIES.values():
        for value, forms in typ["behaviors"].items():
            assert len(forms["vp"]) == len(forms["np"]), value
            for surface in forms["vp"] + forms["np"]:
                assert surface not in seen, (surface, value)
                seen[surface] = value
    for slot, a, b, _kind in PAIRS:
        for left, right in zip(_surfaces(slot, a), _surfaces(slot, b)):
            assert left != right, (slot, a, b)
        assert len(_surfaces(slot, a)) == len(_surfaces(slot, b)), (slot, a, b)


def _behavior(behavior):
    for typ in TYPOLOGIES.values():
        if behavior in typ["behaviors"]:
            return typ["behaviors"][behavior]
    raise KeyError(behavior)


def _surfaces(slot, value):
    if slot == "actor":
        return ACTORS[value]
    if slot == "qualifier":
        return QUALIFIERS[value]
    if slot == "param":
        return PARAMS[value]
    return _behavior(value)["vp"]


_self_check()


def concept_id(concept):
    return "|".join(part or "-" for part in concept)


def _cap(text):
    return text[:1].upper() + text[1:]


def _lower_first(text):
    return text[:1].lower() + text[1:]


def render(concept, r):
    """The paraphrase layer: one latent concept -> one sentence."""
    actors = ACTORS[concept.actor]
    forms = _behavior(concept.behavior)
    actor = actors[r.a % len(actors)]
    vp = forms["vp"][r.b % len(forms["vp"])]
    np_ = forms["np"][r.b % len(forms["np"])]
    quals = QUALIFIERS[concept.qualifier]
    qual = quals[r.q % len(quals)]
    param = ""
    if concept.param:
        params = PARAMS[concept.param]
        param = params[r.p % len(params)]
    tail = (" " + param) if param else ""
    template = r.template % N_TEMPLATES
    if template == 0:
        body = "%s %s %s%s" % (actor, vp, qual, tail)
    elif template == 1:
        body = "%s by %s %s%s" % (np_, actor, qual, tail)
    elif template == 2:
        body = ("%s, %s %s %s" % (param, actor, vp, qual)) if param else "%s, %s %s" % (qual, actor, vp)
    elif template == 3:
        body = "%s %s %s %s%s" % (SCAFFOLDS[r.scaffold % len(SCAFFOLDS)], actor, vp, qual, tail)
    else:
        body = "%s %s%s, %s" % (actor, vp, tail, qual)
    body = _cap(body)
    if r.prefix >= 0:
        body = PREFIXES[r.prefix % len(PREFIXES)] + _lower_first(body)
    if r.suffix >= 0:
        body += SUFFIXES[r.suffix % len(SUFFIXES)]
    return body + "."


def random_rendering(rng, context=False):
    return Rendering(rng.randrange(N_TEMPLATES), rng.randrange(12), rng.randrange(12), rng.randrange(12),
                     rng.randrange(12), rng.randrange(len(SCAFFOLDS)),
                     rng.randrange(len(PREFIXES)) if context and rng.random() < 0.6 else -1,
                     rng.randrange(len(SUFFIXES)) if context and rng.random() < 0.6 else -1)


def random_concept(rng):
    typology = rng.choice(sorted(TYPOLOGIES))
    spec = TYPOLOGIES[typology]
    return Concept(typology, rng.choice(spec["actors"]), rng.choice(sorted(spec["behaviors"])),
                   rng.choice(sorted(QUALIFIERS)),
                   rng.choice(sorted(PARAMS)) if rng.random() < 0.6 else "")


def same_value_surface_pairs():
    """Every pair of alternative surfaces of ONE slot value (the paraphrase layer's
    synonym space). The harness uses it to measure how much of that space a matcher's
    lexicon covers; the generator itself makes no use of it."""
    out = []
    tables = [("actor", ACTORS), ("qualifier", QUALIFIERS), ("param", PARAMS)]
    for slot, table in tables:
        for value in sorted(table):
            s = table[value]
            out.extend((slot, value, s[i], s[j]) for i in range(len(s)) for j in range(i + 1, len(s)))
    for typology in sorted(TYPOLOGIES):
        for value in sorted(TYPOLOGIES[typology]["behaviors"]):
            s = TYPOLOGIES[typology]["behaviors"][value]["vp"]
            out.extend(("behavior", value, s[i], s[j]) for i in range(len(s)) for j in range(i + 1, len(s)))
    return out


# ---- publications and source passages ---------------------------------------------------------
class _Publications:
    def __init__(self, rng):
        self.rng = rng
        self.by_typology = {}
        self.serial = 0

    def _new(self, typology):
        code, issuer, _country = self.rng.choice(ISSUERS)
        self.serial += 1
        year = self.rng.choice([2023, 2024, 2025, 2026])
        kind = self.rng.choice(PUBLICATION_KINDS)
        pub = {
            "source_id": "PUB-%s-%d-%03d" % (code, year, self.serial),
            "issuer": issuer,
            "title": "%s %d-%02d: %s" % (kind, year, self.rng.randint(1, 40),
                                         TYPOLOGIES[typology]["label"].lower()),
            "published": "%d-%02d-%02d" % (year, self.rng.randint(1, 12), self.rng.randint(1, 28)),
        }
        self.by_typology.setdefault(typology, []).append(pub)
        return pub

    def pick(self, typology, exclude=(), fresh=0.15):
        pool = [p for p in self.by_typology.get(typology, []) if p["source_id"] not in exclude]
        if not pool or self.rng.random() < fresh:
            return self._new(typology)
        return self.rng.choice(pool)


def passage(statement, rng):
    """The source text a quote is lifted from: the statement inside surrounding context."""
    before = rng.sample(FILLERS, rng.randint(1, 2))
    after = rng.sample(FILLERS, rng.randint(1, 2))
    return " ".join(before + [statement] + after)


def reflow(text, rng):
    """Extraction noise that must NOT defeat verification: line wraps, doubled and
    non-breaking spaces. The words are untouched."""
    words = text.split(" ")
    out = [words[0]]
    run = 0
    for word in words[1:]:
        run += 1
        if run >= rng.randint(8, 13):
            out.append(rng.choice(["\n", "\n", "  ", "\u00a0", " \n  "]))
            run = 0
        else:
            out.append(" ")
        out.append(word)
    return "".join(out)


def retype(text):
    """Swap typographic and plain quote marks (a difference verification must tolerate)."""
    if any(mark in text for mark in "\u2018\u2019\u201c\u201d"):
        return (text.replace("\u2018", "'").replace("\u2019", "'")
                .replace("\u201c", '"').replace("\u201d", '"'))
    if "'" in text:
        return text.replace("'", "\u2019")
    return text.replace(" ", "\u00a0", 1)


_NOT_ALNUM = re.compile(r"[\W_]+")


def _loose(text):
    """Letters and digits only, lower case: the collision guard's notion of one text."""
    return " ".join(_NOT_ALNUM.sub(" ", text).lower().split())


# ---- the reconciliation population ------------------------------------------------------------
NOVEL_MIX = [("novel_plain", 0.24), ("novel_same_typology", 0.14), ("novel_decisive_word", 0.16),
             ("novel_role_reversal", 0.06), ("novel_decisive_threshold", 0.15),
             ("novel_shared_vocabulary", 0.15), ("novel_clause_changed", 0.10)]
KNOWN_MIX = [("duplicate_exact", 0.15), ("duplicate_reflowed", 0.10), ("variant_verbatim_new_source", 0.15),
             ("variant_reordered", 0.15), ("variant_synonym", 0.20), ("variant_amount", 0.08),
             ("variant_context", 0.07), ("variant_full", 0.10)]
BAD_KINDS = ["altered_word", "altered_number", "dropped_word", "truncated_rejoined", "paraphrased",
             "absent"]
CLASS_MIX = {"novel": 0.60, "known": 0.32, "bad_quote": 0.08}


def _weighted(rng, mix):
    roll, acc = rng.random(), 0.0
    for name, weight in mix:
        acc += weight
        if roll < acc:
            return name
    return mix[-1][0]


class _Builder:
    def __init__(self, rng, n_entries):
        self.rng = rng
        self.pubs = _Publications(rng)
        self.inventory = {}          # concept -> entry record (with private fields)
        self.entries = []
        self.text_owner = {}         # loose text -> concept id (collision guard)
        self._build_inventory(n_entries)
        self.inventory_concepts = set(self.inventory)

    def _claim(self, text, concept):
        key = _loose(text)
        owner = self.text_owner.setdefault(key, concept_id(concept))
        return owner == concept_id(concept)

    def _build_inventory(self, n_entries):
        rng = self.rng
        while len(self.entries) < n_entries:
            concept = random_concept(rng)
            if concept in self.inventory:
                continue
            r = random_rendering(rng)
            statement = render(concept, r)
            if not self._claim(statement, concept):
                continue
            pub = self.pubs.pick(concept.typology, fresh=0.25)
            entry = {
                "flag_id": "RF-%06d" % (len(self.entries) + 1),
                "concept": concept,
                "wordings": [{"rendering": r, "statement": statement, "pub": pub,
                              "passage": passage(statement, rng)}],
            }
            if rng.random() < 0.25:
                r2 = random_rendering(rng)
                second = render(concept, r2)
                if _loose(second) != _loose(statement) and self._claim(second, concept):
                    pub2 = self.pubs.pick(concept.typology, exclude=(pub["source_id"],))
                    entry["wordings"].append({"rendering": r2, "statement": second, "pub": pub2,
                                              "passage": passage(second, rng)})
            self.inventory[concept] = entry
            self.entries.append(entry)

    def inventory_json(self):
        entries = []
        for entry in self.entries:
            entries.append({
                "flag_id": entry["flag_id"],
                "statement": entry["wordings"][0]["statement"],
                "typology": TYPOLOGIES[entry["concept"].typology]["label"],
                "status": "ACTIVE",
                "origin": {"kind": "seed"},
                "sources": [dict(w["pub"], quote=w["statement"]) for w in entry["wordings"]],
            })
        return {"schema": "red-flag-inventory/1", "institution": "Harborview Financial Group",
                "version": 1, "entries": entries}

    # -- latent concept for each category -------------------------------------------------
    def _novel(self, category):
        rng = self.rng
        for _ in range(400):
            base = rng.choice(self.entries)
            c = base["concept"]
            r0 = base["wordings"][0]["rendering"]
            if category == "novel_plain":
                concept, r, base_id = random_concept(rng), random_rendering(rng), ""
            elif category == "novel_same_typology":
                others = [b for b in sorted(TYPOLOGIES[c.typology]["behaviors"])
                          if b != c.behavior and PARTNER.get(("behavior", c.behavior), ("",))[0] != b]
                concept = c._replace(behavior=rng.choice(others))
                r, base_id = random_rendering(rng), base["flag_id"]
            elif category in ("novel_decisive_word", "novel_role_reversal"):
                want = "reversal" if category == "novel_role_reversal" else "word"
                options = [(slot, PARTNER[(slot, getattr(c, slot))][0])
                           for slot in ("actor", "behavior", "qualifier")
                           if PARTNER.get((slot, getattr(c, slot)), ("", ""))[1] == want]
                if not options:
                    continue
                slot, partner = rng.choice(options)
                concept, r, base_id = c._replace(**{slot: partner}), r0, base["flag_id"]
            elif category == "novel_decisive_threshold":
                if ("param", c.param) not in PARTNER:
                    continue
                concept = c._replace(param=PARTNER[("param", c.param)][0])
                r, base_id = r0, base["flag_id"]
            elif category == "novel_shared_vocabulary":
                slot = rng.choice(["actor", "qualifier"])
                pool = sorted(ACTORS) if slot == "actor" else sorted(QUALIFIERS)
                current = getattr(c, slot)
                partner = PARTNER.get((slot, current), ("",))[0]
                concept = c._replace(**{slot: rng.choice([v for v in pool if v not in (current, partner)])})
                r, base_id = r0, base["flag_id"]
            else:  # novel_clause_changed
                concept = c._replace(param="" if c.param else rng.choice(sorted(PARAMS)))
                r, base_id = r0, base["flag_id"]
            if concept in self.inventory_concepts:
                continue
            statement = render(concept, r)
            if not self._claim(statement, concept):
                continue
            return concept, statement, base_id
        raise RuntimeError("could not construct a %s case" % category)

    def _known(self, category):
        rng = self.rng
        for _ in range(400):
            entry = rng.choice(self.entries)
            concept = entry["concept"]
            wording = rng.choice(entry["wordings"])
            r0 = wording["rendering"]
            used = {w["pub"]["source_id"] for w in entry["wordings"]}
            if category in ("duplicate_exact", "duplicate_reflowed"):
                return entry, wording["statement"], wording["pub"], wording["passage"]
            if category == "variant_verbatim_new_source":
                statement = wording["statement"]
            elif category == "variant_reordered":
                r = r0._replace(template=(r0.template + rng.randint(1, N_TEMPLATES - 1)) % N_TEMPLATES,
                                scaffold=rng.randrange(len(SCAFFOLDS)))
                statement = render(concept, r)
            elif category == "variant_synonym":
                change = rng.sample(["a", "b", "q"], rng.randint(1, 2))
                r = r0._replace(**{slot: getattr(r0, slot) + rng.randint(1, 2) for slot in change})
                statement = render(concept, r)
            elif category == "variant_amount":
                if not concept.param:
                    continue
                statement = render(concept, r0._replace(p=r0.p + rng.randint(1, 2)))
            elif category == "variant_context":
                r = r0._replace(prefix=rng.randrange(len(PREFIXES)) if rng.random() < 0.7 else -1,
                                suffix=rng.randrange(len(SUFFIXES)) if rng.random() < 0.7 else -1)
                if r.prefix < 0 and r.suffix < 0:
                    r = r._replace(prefix=0)
                statement = render(concept, r)
            else:  # variant_full
                statement = render(concept, random_rendering(rng, context=True))
            if category != "variant_verbatim_new_source" and any(
                    _loose(statement) == _loose(w["statement"]) for w in entry["wordings"]):
                continue
            if not self._claim(statement, concept):
                continue
            pub = self.pubs.pick(concept.typology, exclude=used)
            return entry, statement, pub, passage(statement, rng)
        raise RuntimeError("could not construct a %s case" % category)

    def _corrupt(self, kind, concept, statement, source_text):
        """Return a quote that is NOT a verbatim extract of ``source_text``."""
        rng = self.rng
        words = statement.split(" ")
        if kind == "altered_number":
            idx = [i for i, w in enumerate(words) if any(ch.isdigit() for ch in w)]
            if idx:
                i = rng.choice(idx)
                words[i] = "".join(str((int(ch) + 3) % 10) if ch.isdigit() else ch for ch in words[i])
                return " ".join(words), kind
            kind = "altered_word"
        if kind == "altered_word":
            idx = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha()]
            i = rng.choice(idx)
            words[i] = rng.choice([w for w in SWAP_WORDS if w != words[i].lower()])
            return " ".join(words), kind
        if kind == "dropped_word":
            i = rng.randrange(2, len(words) - 2)
            return " ".join(words[:i] + words[i + 1:]), kind
        if kind == "truncated_rejoined":
            head = rng.randint(3, max(3, len(words) // 2 - 1))
            gap = rng.randint(2, 3)
            joiner = rng.choice([" ", " ... ", " \u2026 ", " [...] "])
            return " ".join(words[:head]) + joiner + " ".join(words[head + gap:]), kind
        if kind == "paraphrased":
            for _ in range(40):
                other = render(concept, random_rendering(rng))
                if _loose(other) != _loose(statement) and other not in source_text:
                    return other, kind
            return self._corrupt("altered_word", concept, statement, source_text)
        for _ in range(40):  # absent
            other = rng.choice(self.entries)
            if other["concept"] != concept and other["wordings"][0]["statement"] not in source_text:
                return other["wordings"][0]["statement"], "absent"
        return self._corrupt("altered_word", concept, statement, source_text)

    def candidate(self, n):
        rng = self.rng
        klass = _weighted(rng, sorted(CLASS_MIX.items()))
        base_class = klass
        if klass == "bad_quote":
            base_class = "novel" if rng.random() < 0.5 else "known"
        base_flag = ""
        if base_class == "novel":
            category = _weighted(rng, NOVEL_MIX)
            concept, statement, base_flag = self._novel(category)
            pub = self.pubs.pick(concept.typology)
            source_text = passage(statement, rng)
            true_flag = ""
        else:
            category = _weighted(rng, KNOWN_MIX)
            if klass == "bad_quote" and category.startswith("duplicate"):
                category = "variant_synonym"
            entry, statement, pub, source_text = self._known(category)
            concept, true_flag = entry["concept"], entry["flag_id"]
        quote, noise, bad_kind = statement, "none", ""
        if klass == "bad_quote":
            quote, bad_kind = self._corrupt(rng.choice(BAD_KINDS), concept, statement, source_text)
            category = "bad_quote"
        elif category != "duplicate_exact":
            roll = rng.random()
            if category == "duplicate_reflowed" or roll < 0.5:
                noise = rng.choice(["reflow", "retype", "both"])
                if noise in ("reflow", "both"):
                    source_text = reflow(source_text, rng)
                if noise in ("retype", "both"):
                    quote = retype(quote)
        record = {
            "candidate_id": "CAND-%06d" % n,
            "source": dict(pub),
            "typology": TYPOLOGIES[concept.typology]["label"],
            "quote": quote,
            "source_text": source_text,
        }
        truth = {
            "concept_id": concept_id(concept), "class": klass, "category": category,
            "in_inventory": concept in self.inventory_concepts, "true_flag_id": true_flag,
            "base_flag_id": base_flag, "quote_is_verbatim": klass != "bad_quote",
            "bad_kind": bad_kind, "noise": noise,
        }
        return record, truth


# ---- the regulatory-horizon population ------------------------------------------------------
H_TYPES = {
    "RULEMAKING": ["PROPOSED", "COMMENT_CLOSED", "FINAL", "EFFECTIVE"],
    "LEGISLATION": ["INTRODUCED", "COMMITTEE", "PASSED", "ENACTED"],
    "ENFORCEMENT": ["ANNOUNCED", "CONTESTED", "SETTLED", "CLOSED"],
    "GUIDANCE": ["DRAFT", "ISSUED", "REVISED", "WITHDRAWN"],
    "CONSULTATION": ["OPEN", "EXTENDED", "CLOSED", "RESPONSE_PUBLISHED"],
}
H_TOPICS = ["transaction monitoring", "beneficial ownership reporting", "travel rule compliance",
            "sanctions screening of trade finance", "customer due diligence for correspondent accounts",
            "suspicious activity reporting timelines", "stablecoin reserve disclosure",
            "oversight of cash-intensive businesses", "screening of politically exposed persons",
            "payment transparency", "outsourcing of compliance functions", "record retention",
            "risk assessment of new products", "independent testing of controls"]
H_SEGMENTS = ["banks", "payment institutions", "virtual asset service providers", "credit unions",
              "insurers", "money services businesses", "trust and company service providers",
              "broker-dealers"]
H_FIRMS = ["Meridian Digital Exchange", "Tashkuvan Remit Ltd", "Quellara Trade Finance SA",
           "Balduria Coin Desk", "Korvania Savings Cooperative", "Zembrata Payments Group",
           "Norvenia Custody Partners", "Solvennia Mutual Bank", "Dravellia Brokerage House",
           "Arbequia Money Transfer"]
H_TITLES = {
    "RULEMAKING": ["Rule on {topic} for {segment}", "Rulemaking: {topic} ({segment})",
                   "{Topic} requirements applying to {segment}"],
    "LEGISLATION": ["Bill on {topic} for {segment}", "Draft law: {topic} ({segment})",
                    "{Topic} legislation covering {segment}"],
    "ENFORCEMENT": ["Enforcement action against {firm} over {topic}",
                    "{firm}: penalty for failings in {topic}",
                    "Sanction imposed on {firm} concerning {topic}"],
    "GUIDANCE": ["Guidance on {topic} for {segment}", "Supervisory guidance: {topic} ({segment})",
                 "{Topic}: expectations for {segment}"],
    "CONSULTATION": ["Consultation on {topic} for {segment}", "Call for views: {topic} ({segment})",
                     "{Topic}: consultation with {segment}"],
}
H_INTRO = {
    "RULEMAKING": ["{authority} has a rule in progress on {topic} for {segment}.",
                   "A rule on {topic} is being made by {authority} and applies to {segment}.",
                   "{segment_cap} are in scope of a rule on {topic} from {authority}."],
    "LEGISLATION": ["A bill on {topic} affecting {segment} is before the legislature of {country}.",
                    "Lawmakers in {country} are considering a bill on {topic} for {segment}.",
                    "{segment_cap} would be covered by a bill on {topic} in {country}."],
    "ENFORCEMENT": ["{authority} has taken enforcement action against {firm} for weaknesses in {topic}.",
                    "{firm} is the subject of enforcement action by {authority} relating to {topic}.",
                    "Weaknesses in {topic} led {authority} to act against {firm}."],
    "GUIDANCE": ["{authority} has set out guidance on {topic} for {segment}.",
                 "Guidance on {topic} addressed to {segment} comes from {authority}.",
                 "{segment_cap} are the audience for guidance on {topic} by {authority}."],
    "CONSULTATION": ["{authority} is consulting on {topic} for {segment}.",
                     "Views are sought by {authority} on {topic} as it applies to {segment}.",
                     "{segment_cap} are invited by {authority} to comment on {topic}."],
}
H_OBLIGATION = ["Covered firms {modal} file a control attestation {freq}.",
                "A control attestation {modal} be filed {freq} by covered firms.",
                "Firms in scope {modal} submit an attestation of controls {freq}."]
H_SCOPE = ["Firms with fewer than {k} customers are {scope} the requirement.",
           "The requirement leaves firms below {k} customers {scope} it.",
           "Any firm serving under {k} customers is {scope} the requirement."]
H_DATE = ["The next key date is {date}.", "The relevant date is {date}.", "The date to note is {date}."]
H_AMOUNT = ["The penalty is {amount} million.", "A penalty of {amount} million applies.",
            "The amount of the penalty is {amount} million."]
H_EXTRA = ["An independent review of the control framework is also required.",
           "In addition, the control framework is to be independently reviewed.",
           "Independent review of the control framework has been added."]
H_FATES = [("unchanged_verbatim", 0.32), ("unchanged_reworded", 0.15), ("material", 0.38),
           ("not_seen", 0.15)]
H_CHANGES = ["stage", "date", "number", "modal", "frequency", "scope_word", "obligation_added"]


def _h_render(m, style):
    issuer = ISSUERS[m["issuer"]]
    fields = {"authority": issuer[1], "country": issuer[2], "topic": m["topic"], "Topic": _cap(m["topic"]),
              "segment": m["segment"], "segment_cap": _cap(m["segment"]), "firm": m["firm"]}
    t, i, o, s, d, x = style
    title = H_TITLES[m["type"]][t % 3].format(**fields)
    parts = [H_INTRO[m["type"]][i % 3].format(**fields)]
    if m["type"] == "ENFORCEMENT":
        parts.append(H_AMOUNT[o % 3].format(amount=m["amount"]))
    parts.append(H_OBLIGATION[o % 3].format(modal=m["modal"], freq=m["freq"]))
    parts.append(H_SCOPE[s % 3].format(k="{:,}".format(m["k"]), scope=m["scope"]))
    parts.append(H_DATE[d % 3].format(date=m["date"]))
    if m["extra"]:
        parts.append(H_EXTRA[x % 3])
    return title, " ".join(parts)


def _h_date(rng):
    return "%d-%02d-%02d" % (rng.choice([2026, 2027]), rng.randint(1, 12), rng.randint(1, 28))


def _h_new_matter(rng, lid, twin_of=None):
    if twin_of is not None:
        m = dict(twin_of)
        m["segment"] = rng.choice([s for s in H_SEGMENTS if s != twin_of["segment"]])
        m["firm"] = rng.choice([f for f in H_FIRMS if f != twin_of["firm"]])
    else:
        m = {"issuer": rng.randrange(len(ISSUERS)), "type": rng.choice(sorted(H_TYPES)),
             "topic": rng.choice(H_TOPICS), "segment": rng.choice(H_SEGMENTS),
             "firm": rng.choice(H_FIRMS)}
    m.update({
        "lid": lid, "stage": rng.randrange(0, 2), "date": _h_date(rng),
        "amount": "%d.%d" % (rng.randint(1, 60), rng.randint(0, 9)),
        "modal": rng.choice(["must", "may"]), "freq": rng.choice(["annually", "quarterly", "monthly"]),
        "k": rng.choice([50, 500, 5000, 50000]), "scope": rng.choice(["exempt from", "subject to"]),
        "extra": False, "has_reference": rng.random() < 0.7, "has_date_field": rng.random() < 0.6,
        "style": tuple(rng.randrange(3) for _ in range(6)),
    })
    m["reference"] = "%s/%d/%04d" % (ISSUERS[m["issuer"]][0], rng.choice([2025, 2026]), lid)
    return m


def _h_mutate(rng, m):
    kind = rng.choice(H_CHANGES)
    if kind == "stage" and m["stage"] >= 3:
        kind = "date"
    if kind == "stage":
        m["stage"] += 1
    elif kind == "date":
        old = m["date"]
        while m["date"] == old:
            m["date"] = _h_date(rng)
    elif kind == "number":
        if m["type"] == "ENFORCEMENT":
            old = m["amount"]
            while m["amount"] == old:
                m["amount"] = "%d.%d" % (rng.randint(1, 60), rng.randint(0, 9))
        else:
            m["k"] = rng.choice([k for k in (50, 500, 5000, 50000) if k != m["k"]])
    elif kind == "modal":
        m["modal"] = "may" if m["modal"] == "must" else "must"
    elif kind == "frequency":
        m["freq"] = rng.choice([f for f in ("annually", "quarterly", "monthly") if f != m["freq"]])
    elif kind == "scope_word":
        m["scope"] = "subject to" if m["scope"] == "exempt from" else "exempt from"
    else:
        if m["extra"]:
            return _h_mutate(rng, m)
        m["extra"] = True
    return kind


def _h_key(m):
    return (m["issuer"], m["type"], m["topic"], m["segment"], m["firm"] if m["type"] == "ENFORCEMENT" else "")


def _h_item(rng, m, scan, n, verbatim_noise=False):
    title, summary = _h_render(m, m["style"])
    if verbatim_noise:
        roll = rng.random()
        if roll < 0.35:
            summary = reflow(summary, rng)
        elif roll < 0.6:
            title = title.upper()
        elif roll < 0.8:
            title, summary = "  " + title + " ", summary.replace(" ", "\u00a0", 2)
    issuer = ISSUERS[m["issuer"]]
    return {
        "item_id": "ITEM-%02d-%05d" % (scan, n),
        "authority": issuer[1],
        "jurisdiction": issuer[2],
        "development_type": m["type"],
        "reference": m["reference"] if m["has_reference"] else "",
        "title": title,
        "summary": summary,
        "stage": H_TYPES[m["type"]][m["stage"]],
        "key_date": m["date"] if m["has_date_field"] else "",
    }


def build_horizon(rng, n_matters, n_scans=3):
    matters, keys, scans, truth = [], set(), [], {}
    next_lid = 1

    def add(twin_of=None):
        nonlocal next_lid
        for _ in range(200):
            m = _h_new_matter(rng, next_lid, twin_of)
            if _h_key(m) not in keys:
                keys.add(_h_key(m))
                matters.append(m)
                next_lid += 1
                return m
        return None

    while len(matters) < n_matters:
        add()
    for scan in range(n_scans):
        items, n = [], 0
        if scan == 0:
            for m in matters:
                n += 1
                item = _h_item(rng, m, scan, n)
                truth[item["item_id"]] = {"latent_matter": m["lid"], "fate": "new", "change": ""}
                items.append(item)
        else:
            existing = list(matters)
            for m in existing:
                fate = _weighted(rng, H_FATES)
                if fate == "not_seen":
                    continue
                change = ""
                if fate == "material":
                    change = _h_mutate(rng, m)
                    if rng.random() < 0.3:
                        m["style"] = tuple(rng.randrange(3) for _ in range(6))
                elif fate == "unchanged_reworded":
                    old = m["style"]
                    while m["style"] == old or _h_render(m, m["style"]) == _h_render(m, old):
                        m["style"] = tuple(rng.randrange(3) for _ in range(6))
                n += 1
                item = _h_item(rng, m, scan, n, verbatim_noise=(fate == "unchanged_verbatim"))
                truth[item["item_id"]] = {"latent_matter": m["lid"], "fate": fate, "change": change}
                items.append(item)
            for _ in range(max(1, int(0.12 * len(existing)))):
                twin = rng.random() < 0.4
                m = add(rng.choice(existing) if twin else None)
                if m is None:
                    continue
                n += 1
                item = _h_item(rng, m, scan, n)
                truth[item["item_id"]] = {"latent_matter": m["lid"],
                                          "fate": "new_twin" if twin else "new", "change": ""}
                items.append(item)
            rng.shuffle(items)
        scans.append({"scan_date": "2026-%02d-%02d" % (3 + scan, 2 + 7 * (scan % 3)), "items": items})
    return scans, truth


def build_population(seed, entries, candidates, matters):
    rng = random.Random(seed)
    builder = _Builder(rng, entries)
    records, truth = [], {}
    for n in range(1, candidates + 1):
        record, label = builder.candidate(n)
        records.append(record)
        truth[record["candidate_id"]] = label
    inventory = builder.inventory_json()
    flag_concepts = {entry["flag_id"]: concept_id(entry["concept"]) for entry in builder.entries}
    scans, horizon_truth = build_horizon(random.Random(seed * 7919 + 17), matters)
    return {
        "inventory": inventory,
        "intake": {"schema": "red-flag-candidates/1", "intake_id": "INTAKE-%d" % seed,
                   "candidates": records},
        "horizon_scans": {"schema": "regulatory-horizon-scans/1", "scans": scans},
        "truth": {"schema": "red-flag-truth/1", "flags": flag_concepts, "candidates": truth,
                  "horizon": horizon_truth},
    }


def _dump(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--entries", type=int, default=600, help="red flags already in the inventory")
    ap.add_argument("--candidates", type=int, default=3600, help="candidates in the intake")
    ap.add_argument("--matters", type=int, default=800, help="regulatory matters in the first scan")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data")
    args = ap.parse_args(argv)
    population = build_population(args.seed, args.entries, args.candidates, args.matters)
    os.makedirs(args.out, exist_ok=True)
    _dump(os.path.join(args.out, "inventory.json"), population["inventory"])
    _dump(os.path.join(args.out, "candidates.json"), population["intake"])
    _dump(os.path.join(args.out, "horizon-scans.json"), population["horizon_scans"])
    _dump(os.path.join(args.out, "truth.json"), population["truth"])
    labels = population["truth"]["candidates"].values()
    print("wrote %d inventory entries, %d candidates (%d novel, %d known, %d unverifiable quotes), "
          "%d horizon scans -> %s/" % (
              len(population["inventory"]["entries"]), len(population["intake"]["candidates"]),
              sum(1 for t in labels if t["class"] == "novel"),
              sum(1 for t in labels if t["class"] == "known"),
              sum(1 for t in labels if t["class"] == "bad_quote"),
              len(population["horizon_scans"]["scans"]), args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
