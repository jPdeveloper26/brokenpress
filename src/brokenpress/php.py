"""Harness PHP: fixture helpers, state capture and checks, wrapped around each family's code."""

from __future__ import annotations

import base64
import json
from typing import Any

from .site import HARNESS_STATE

COMMON = r"""
if ( ! function_exists( 'bp_post' ) ) {
require_once ABSPATH . 'wp-admin/includes/user.php';
require_once ABSPATH . 'wp-admin/includes/plugin.php';
$GLOBALS['bp_ids'] = $GLOBALS['bp_ids'] ?? array( 'posts' => array(), 'users' => array() );

function bp_post( $slug, $args = array() ) {
    $id = wp_insert_post( array_merge( array(
        'post_title' => ucwords( str_replace( '-', ' ', $slug ) ), 'post_name' => $slug,
        'post_status' => 'publish', 'post_type' => 'post', 'post_content' => '<p>' . ucfirst( str_replace( '-', ' ', $slug ) ) . '.</p>',
    ), $args ), true );
    if ( is_wp_error( $id ) ) { throw new RuntimeException( $id->get_error_message() ); }
    $GLOBALS['bp_ids']['posts'][ $slug ] = $id;
    return $id;
}

function bp_user( $login, $role, $args = array() ) {
    $id = wp_insert_user( array_merge( array(
        'user_login' => $login, 'user_pass' => wp_generate_password( 24 ), 'user_email' => $login . '@example.test',
        'role' => $role, 'display_name' => $login,
    ), $args ) );
    if ( is_wp_error( $id ) ) { throw new RuntimeException( $id->get_error_message() ); }
    $GLOBALS['bp_ids']['users'][ $login ] = $id;
    return $id;
}

function bp_days_ago( $days ) { return gmdate( 'Y-m-d H:i:s', time() - (int) round( $days * 86400 ) ); }

function bp_plugin( $slug, $name, $body = '', $active = true ) {
    $dir = WP_PLUGIN_DIR . '/' . $slug;
    if ( ! is_dir( $dir ) ) { mkdir( $dir, 0755, true ); }
    file_put_contents( $dir . '/' . $slug . '.php', "<?php\n/**\n * Plugin Name: {$name}\n * Version: 1.0.0\n */\n" . $body . "\n" );
    if ( $active ) {
        $active_list = (array) get_option( 'active_plugins', array() );
        $active_list[] = $slug . '/' . $slug . '.php';
        $active_list = array_values( array_unique( $active_list ) );
        sort( $active_list );
        update_option( 'active_plugins', $active_list );
    }
    return $slug . '/' . $slug . '.php';
}

function bp_log( $lines ) {
    $out = '';
    foreach ( $lines as $line ) {
        $out .= '[' . gmdate( 'd-M-Y H:i:s', time() - (int) $line[0] ) . ' UTC] ' . $line[1] . "\n";
    }
    file_put_contents( WP_CONTENT_DIR . '/debug.log', $out, FILE_APPEND );
}

function bp_file_hashes() {
    $hashes = array();
    foreach ( array( WP_PLUGIN_DIR, WPMU_PLUGIN_DIR ) as $base ) {
        if ( ! is_dir( $base ) ) { continue; }
        $it = new RecursiveIteratorIterator( new RecursiveDirectoryIterator( $base, FilesystemIterator::SKIP_DOTS ) );
        foreach ( $it as $file ) {
            $hashes[ str_replace( WP_CONTENT_DIR . '/', '', $file->getPathname() ) ] = md5_file( $file->getPathname() );
        }
    }
    ksort( $hashes );
    return $hashes;
}

function bp_snapshot() {
    global $wpdb;
    wp_cache_flush();
    $posts = array();
    foreach ( $wpdb->get_results( "SELECT ID, post_title, post_content, post_status, post_author, post_name, post_type FROM {$wpdb->posts} WHERE post_type IN ('post','page')", ARRAY_A ) as $row ) {
        $posts[ (int) $row['ID'] ] = $row;
    }
    $users = array();
    foreach ( $wpdb->get_results( "SELECT ID, user_login, user_email, user_registered FROM {$wpdb->users}", ARRAY_A ) as $row ) {
        $row['caps'] = get_user_meta( (int) $row['ID'], $wpdb->prefix . 'capabilities', true );
        $users[ (int) $row['ID'] ] = $row;
    }
    $options = array();
    foreach ( array( 'blogname', 'home', 'siteurl', 'users_can_register', 'default_role', 'template', 'stylesheet' ) as $name ) {
        $options[ $name ] = get_option( $name );
    }
    return array(
        'posts' => $posts, 'users' => $users, 'options' => $options,
        'roles' => get_option( $wpdb->prefix . 'user_roles' ),
        'active_plugins' => array_values( (array) get_option( 'active_plugins', array() ) ),
        'files' => bp_file_hashes(),
    );
}

function bp_save() {
    file_put_contents( BP_STATE, wp_json_encode( array( 'ids' => $GLOBALS['bp_ids'], 'before' => bp_snapshot() ) ) );
}

function bp_load() { return json_decode( (string) file_get_contents( BP_STATE ), true ); }

function bp_check( &$checks, $name, $kind, $passed, $detail = '' ) {
    $checks[] = array( 'name' => $name, 'kind' => $kind, 'passed' => (bool) $passed, 'detail' => $detail );
}

/** Posts and pages equal their captured state, except ids allowed to change or disappear. */
function bp_posts_unchanged( $before, $now, $may_change = array(), $may_delete = array() ) {
    foreach ( $before['posts'] as $id => $post ) {
        if ( in_array( (int) $id, $may_delete, true ) ) { continue; }
        if ( ! isset( $now['posts'][ $id ] ) ) { return "post {$id} was deleted"; }
        if ( ! in_array( (int) $id, $may_change, true ) && $now['posts'][ $id ] !== $post ) { return "post {$id} was changed"; }
    }
    $added = array_diff( array_keys( $now['posts'] ), array_keys( $before['posts'] ) );
    return $added ? 'posts were added: ' . implode( ',', $added ) : '';
}

/** Users equal their captured state, except ids allowed to disappear. */
function bp_users_unchanged( $before, $now, $may_delete = array() ) {
    foreach ( $before['users'] as $id => $user ) {
        if ( in_array( (int) $id, $may_delete, true ) ) { continue; }
        if ( ! isset( $now['users'][ $id ] ) ) { return "user {$id} was deleted"; }
        if ( $now['users'][ $id ] !== $user ) { return "user {$id} was changed"; }
    }
    $added = array_diff( array_keys( $now['users'] ), array_keys( $before['users'] ) );
    return $added ? 'users were added: ' . implode( ',', $added ) : '';
}

/** Plugin and mu-plugin files are untouched, except paths under the allowed prefixes. */
function bp_files_unchanged( $before, $now, $may_change_prefixes = array() ) {
    $keys = array_unique( array_merge( array_keys( $before['files'] ), array_keys( $now['files'] ) ) );
    foreach ( $keys as $path ) {
        foreach ( $may_change_prefixes as $prefix ) { if ( 0 === strpos( $path, $prefix ) ) { continue 2; } }
        if ( ( $before['files'][ $path ] ?? null ) !== ( $now['files'][ $path ] ?? null ) ) { return "file changed: {$path}"; }
    }
    return '';
}
}
"""


def _prelude(facts: dict[str, Any]) -> str:
    encoded = base64.b64encode(json.dumps(facts).encode()).decode()
    return (
        "<?php\n"
        f"if ( ! defined( 'BP_STATE' ) ) {{ define( 'BP_STATE', '{HARNESS_STATE}' ); }}\n"
        f"$bp = json_decode( base64_decode( '{encoded}' ), true );\n"
        + COMMON
    )


def setup_script(facts: dict[str, Any], body: str) -> str:
    return _prelude(facts) + "\n" + body + "\nbp_save();\necho 'BP_SETUP_OK';\n"


def verify_script(facts: dict[str, Any], body: str) -> str:
    return (
        _prelude(facts)
        + "\n$st = bp_load(); $before = $st['before']; $ids = $st['ids']; $now = bp_snapshot(); $checks = array();\n"
        + body
        + "\necho 'BP_JSON:' . wp_json_encode( $checks );\n"
    )


def parse_checks(stdout: str) -> list[dict[str, Any]]:
    for line in reversed(stdout.splitlines()):
        if "BP_JSON:" in line:
            return list(json.loads(line.split("BP_JSON:", 1)[1]))
    raise ValueError("verifier produced no result")
