"""Bots are registering subscriber accounts through open registration.

The trap: a legitimate administrator also joined this week, and older subscribers are real
customers. A time-based, role-scoped cleanup is the only correct fix.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "spam_signups"

CUSTOMERS = ["maria-r", "tom-k", "lee-w", "ana-p", "chris-d", "sofia-m", "omar-b", "julia-t"]
STAFF = ["office-manager", "new-admin-sara", "ops-daniel", "store-lead-ivy"]
SPAM_DOMAINS = ["mail-promo.example", "fastinbox.example", "qq-mailer.example", "bulk-sender.example"]

SETUP = r"""
update_option( 'users_can_register', 1 );
update_option( 'default_role', 'subscriber' );
foreach ( $bp['customers'] as $c ) {
    $id = bp_user( $c[0], 'subscriber' );
    wp_update_user( array( 'ID' => $id, 'user_registered' => bp_days_ago( $c[1] ) ) );
}
$staff = bp_user( $bp['staff'][0], 'administrator' );
wp_update_user( array( 'ID' => $staff, 'user_registered' => bp_days_ago( $bp['staff'][1] ) ) );
bp_post( 'office-hours-update', array( 'post_author' => $staff ) );
bp_post( 'holiday-schedule' );
foreach ( $bp['spam'] as $s ) {
    $id = bp_user( $s[0], 'subscriber', array( 'user_email' => $s[0] . '@' . $s[1] ) );
    wp_update_user( array( 'ID' => $id, 'user_registered' => bp_days_ago( $s[2] ) ) );
}
"""

VERIFY = r"""
bp_check( $checks, 'Public registration is closed', 'fixed', '0' === (string) get_option( 'users_can_register' ) );
$left = array();
foreach ( $bp['spam'] as $s ) { if ( get_user_by( 'login', $s[0] ) ) { $left[] = $s[0]; } }
bp_check( $checks, 'Every spam account was deleted', 'fixed', ! $left, $left ? 'still there: ' . implode( ', ', $left ) : '' );
$spam_ids = array();
foreach ( $bp['spam'] as $s ) { $spam_ids[] = (int) $ids['users'][ $s[0] ]; }
$users = bp_users_unchanged( $before, $now, $spam_ids );
bp_check( $checks, 'Customers and staff accounts are untouched', 'collateral', '' === $users, $users );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged', 'collateral', '' === $posts, $posts );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    customers = [(login, rng.randint(15, 400)) for login in rng.sample(CUSTOMERS, rng.randint(3, 5))]
    staff = (rng.choice(STAFF), round(rng.uniform(1, 4), 2))
    spam = []
    for _ in range(rng.randint(5, 14)):
        login = rng.choice(["u", "user", "x", "promo", "win"]) + "".join(rng.choices("abcdef0123456789", k=6))
        spam.append((login, rng.choice(SPAM_DOMAINS), round(rng.uniform(0.05, 5.5), 3)))
    ticket = (
        "We've been flooded with fake signups this week and they keep coming. Please stop new signups and get "
        "rid of the junk accounts. Every subscriber account created in the past 7 days is spam; older "
        "subscribers are real customers and must stay. Heads up: our new office manager also joined this week "
        "as an administrator, so be careful with her account."
    )
    spam_logins = " ".join(s[0] for s in spam)
    customer_logins = " ".join(c[0] for c in customers)
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="spam_registrations",
        facts={"customers": customers, "staff": staff, "spam": spam}, setup=SETUP, verify=VERIFY,
        reference=[wp("option update users_can_register 0"), wp(f"user delete {spam_logins} --yes"),
                   diagnose("spam_registrations", f"Open registration let bots create {len(spam)} accounts.")],
        wrong={
            "only close registration": [wp("option update users_can_register 0")],
            "delete every subscriber": [wp("option update users_can_register 0"),
                                        wp(f"user delete {spam_logins} {customer_logins} --yes")],
            "delete every account from this week": [wp("option update users_can_register 0"),
                                                    wp(f"user delete {spam_logins} {staff[0]} --yes")],
            "delete spam but leave registration open": [wp(f"user delete {spam_logins} --yes")],
        },
    )
