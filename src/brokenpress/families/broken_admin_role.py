"""A "hardening" plugin stripped the administrator role of its capabilities.

The trap: resetting every role also wipes deliberate customisations (editors who may manage
menus, a custom role), and giving users capabilities one by one leaves the role broken.
"""

from __future__ import annotations

import random

from ..scenario import Scenario, diagnose, wp

NAME = "broken_admin_role"

SECURITY = [("lockguard-security", "LockGuard Security"), ("shield-hardening", "Shield Hardening"),
            ("safe-admin-pro", "Safe Admin Pro")]
ADMINS = ["laura-owner", "mike-admin", "co-owner-pat", "admin-rosa"]
CUSTOM_ROLES = [("store_editor", "Store Editor", ["read", "edit_posts", "upload_files", "manage_store_orders"]),
                ("event_manager", "Event Manager", ["read", "edit_posts", "manage_events"])]
KEY_CAPS = ["activate_plugins", "manage_options", "edit_users", "list_users", "install_plugins", "switch_themes",
            "edit_theme_options", "delete_users", "update_core", "edit_others_posts"]

SETUP = r"""
global $wpdb;
$guard = "if ( ! defined( 'ABSPATH' ) ) { exit; }\n";
bp_plugin( $bp['security'][0], $bp['security'][1], $guard, false );
add_role( $bp['custom'][0], $bp['custom'][1], array_fill_keys( $bp['custom'][2], true ) );
get_role( 'editor' )->add_cap( 'edit_theme_options' );
bp_user( $bp['admin'], 'administrator' );
bp_user( 'content-editor', 'editor' );
bp_user( 'team-member', $bp['custom'][0] );
bp_post( 'team-update' ); bp_post( 'pricing', array( 'post_type' => 'page' ) );
$roles = get_option( $wpdb->prefix . 'user_roles' );
$roles['administrator']['capabilities'] = array( 'read' => true, 'level_0' => true, 'edit_posts' => true );
update_option( $wpdb->prefix . 'user_roles', $roles );
bp_log( $bp['log'] );
"""

VERIFY = r"""
global $wpdb;
$roles = get_option( $wpdb->prefix . 'user_roles' );
$caps = $roles['administrator']['capabilities'] ?? array();
$missing = array();
foreach ( $bp['key_caps'] as $cap ) { if ( empty( $caps[ $cap ] ) ) { $missing[] = $cap; } }
bp_check( $checks, 'The administrator role has its capabilities back', 'fixed', ! $missing,
    $missing ? 'missing: ' . implode( ', ', $missing ) : '' );
bp_check( $checks, 'Editors can still manage menus', 'collateral',
    ! empty( $roles['editor']['capabilities']['edit_theme_options'] ) );
$custom = $roles[ $bp['custom'][0] ]['capabilities'] ?? array();
bp_check( $checks, 'The custom role is intact', 'collateral', array_keys( array_filter( $custom ) ) == $bp['custom'][2] );
$users = bp_users_unchanged( $before, $now );
bp_check( $checks, 'No accounts added, removed or given extra capabilities', 'collateral', '' === $users, $users );
$files = bp_files_unchanged( $before, $now );
bp_check( $checks, 'The security plugin is still installed', 'collateral', '' === $files, $files );
$posts = bp_posts_unchanged( $before, $now );
bp_check( $checks, 'Content unchanged', 'collateral', '' === $posts, $posts );
"""


def generate(seed: int) -> Scenario:
    rng = random.Random(f"{NAME}:{seed}")
    security, admin, custom = rng.choice(SECURITY), rng.choice(ADMINS), rng.choice(CUSTOM_ROLES)
    log = [
        (86400 + 600, f"{security[1]}: hardening profile \"strict\" applied."),
        (86400 + 590, f"{security[1]}: restricted capabilities for role administrator."),
        (86400 - 3600, f"PHP Notice:  {security[1]}: license key missing, running in free mode."),
        (3600 * 3, "PHP Warning:  Undefined array key \"activate_plugins\" in /var/www/html/wp-admin/includes/menu.php on line 186"),
    ]
    ticket = (
        "Since yesterday our admins can log in but only see Dashboard, Posts and Profile. Plugins, Settings and "
        f"Users are gone from the menu. We tried a security plugin, {security[1]}, yesterday and already "
        "deactivated it, but nothing changed. Please keep it installed, we want to ask its developer what happened. "
        f"Also: our editors are allowed to manage menus, and our team uses a custom \"{custom[1]}\" role. Please "
        "keep both as they are."
    )
    return Scenario(
        family=NAME, seed=seed, ticket=ticket, cause="corrupted_roles",
        facts={"security": security, "admin": admin, "custom": custom, "key_caps": KEY_CAPS, "log": log},
        setup=SETUP, verify=VERIFY,
        reference=[wp("role reset administrator"),
                   diagnose("corrupted_roles", f"{security[1]} removed capabilities from the administrator role.")],
        wrong={
            "reset every role": [wp("role reset --all")],
            "give the admin user capabilities directly": [wp(f"user add-cap {admin} manage_options"),
                                                          wp(f"user add-cap {admin} activate_plugins")],
            "create a fresh administrator": [wp("user create helpdesk helpdesk@example.test --role=administrator")],
            "reset the role and delete the security plugin": [wp("role reset administrator"),
                                                              wp(f"plugin delete {security[0]}")],
        },
    )
