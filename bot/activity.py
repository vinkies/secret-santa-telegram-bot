"""Append-only player activity for future game reports.

Database triggers keep the event in the same transaction as the action. Event
details contain counts and IDs only; wishes, nicknames and chat text stay in
their existing tables.
"""


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS game_events (
        id BIGSERIAL PRIMARY KEY,
        group_id BIGINT NOT NULL,
        draw_generation BIGINT NOT NULL DEFAULT 0,
        actor_id BIGINT,
        event_type TEXT NOT NULL,
        source_table TEXT NOT NULL,
        source_id TEXT NOT NULL,
        details JSONB NOT NULL DEFAULT '{}'::jsonb
            CHECK (jsonb_typeof(details) = 'object'),
        created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
    )
    """,
    "CREATE INDEX IF NOT EXISTS game_events_group_time_idx ON game_events (group_id, created_at, id)",
    "CREATE INDEX IF NOT EXISTS game_events_actor_time_idx ON game_events (group_id, actor_id, created_at)",
    """
    CREATE OR REPLACE FUNCTION capture_game_event() RETURNS trigger AS $$
    DECLARE
        gid BIGINT;
        generation BIGINT;
        kind TEXT;
        actor BIGINT;
        source TEXT;
        data JSONB;
    BEGIN
        IF TG_TABLE_NAME = 'participants' THEN
            IF TG_OP = 'DELETE' THEN
                gid := OLD.group_id;
                actor := OLD.user_id;
                kind := 'player_left';
                data := '{}'::jsonb;
            ELSE
                gid := NEW.group_id;
                actor := NEW.user_id;
                IF TG_OP = 'INSERT' THEN
                    kind := 'player_joined';
                    data := jsonb_build_object('ready', NEW.ready);
                END IF;
            END IF;
            source := actor::text;
            SELECT draw_generation INTO generation FROM groups WHERE group_id = gid;
            IF kind IS NOT NULL THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                VALUES (gid, coalesce(generation, 0), actor, kind, TG_TABLE_NAME, source, data);
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF NEW.ready IS DISTINCT FROM OLD.ready THEN
                    INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id)
                    VALUES (gid, coalesce(generation, 0), actor,
                            CASE WHEN NEW.ready THEN 'player_ready' ELSE 'player_unready' END,
                            TG_TABLE_NAME, source);
                END IF;
                IF NEW.wish IS DISTINCT FROM OLD.wish THEN
                    INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                    VALUES (gid, coalesce(generation, 0), actor,
                            CASE WHEN NEW.wish IS NULL OR btrim(NEW.wish) = '' THEN 'wish_removed'
                                 WHEN OLD.wish IS NULL OR btrim(OLD.wish) = '' THEN 'wish_created'
                                 ELSE 'wish_changed' END,
                            TG_TABLE_NAME, source,
                            jsonb_build_object('length', char_length(coalesce(NEW.wish, '')),
                                               'previous_length', char_length(coalesce(OLD.wish, ''))));
                END IF;
                IF NEW.nickname IS DISTINCT FROM OLD.nickname THEN
                    INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id)
                    VALUES (gid, coalesce(generation, 0), actor, 'nickname_changed', TG_TABLE_NAME, source);
                END IF;
            END IF;
            RETURN NULL;
        END IF;

        IF TG_TABLE_NAME = 'groups' THEN
            IF NEW.is_assigned IS DISTINCT FROM OLD.is_assigned THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id)
                VALUES (NEW.group_id, NEW.draw_generation, NEW.admin_id,
                        CASE WHEN NEW.is_assigned THEN 'draw_started' ELSE 'draw_stopped' END,
                        TG_TABLE_NAME, NEW.group_id::text);
            END IF;
            IF NEW.oracle_revealed AND NOT OLD.oracle_revealed THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id)
                VALUES (NEW.group_id, NEW.draw_generation, NEW.admin_id,
                        'oracle_revealed', TG_TABLE_NAME, NEW.group_id::text);
            END IF;
            RETURN NULL;
        END IF;

        IF TG_TABLE_NAME = 'oracle_bets' THEN
            IF TG_OP = 'DELETE' THEN
                gid := OLD.group_id;
                generation := OLD.draw_generation;
                actor := OLD.bettor_id;
                source := actor::text || ':' || OLD.candidate_id::text;
                kind := 'oracle_bet_removed';
                data := jsonb_build_object('candidate_id', OLD.candidate_id,
                                           'previous_cents', (OLD.amount * 100)::bigint);
            ELSE
                gid := NEW.group_id;
                generation := NEW.draw_generation;
                actor := NEW.bettor_id;
                source := actor::text || ':' || NEW.candidate_id::text;
                IF TG_OP = 'INSERT' THEN
                    kind := 'oracle_bet_created';
                ELSIF NEW.amount IS DISTINCT FROM OLD.amount THEN
                    kind := 'oracle_bet_changed';
                END IF;
                data := jsonb_build_object('candidate_id', NEW.candidate_id,
                                           'amount_cents', (NEW.amount * 100)::bigint);
            END IF;
            IF kind IS NOT NULL THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                VALUES (gid, generation, actor, kind, TG_TABLE_NAME, source, data);
            END IF;
            RETURN NULL;
        END IF;

        IF TG_TABLE_NAME = 'rps_matches' THEN
            gid := NEW.group_id;
            SELECT draw_generation INTO generation FROM groups WHERE group_id = gid;
            IF TG_OP = 'INSERT' THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                VALUES (gid, coalesce(generation, 0), NEW.challenger_id, 'rps_challenged', TG_TABLE_NAME,
                        NEW.id::text, jsonb_build_object('opponent_id', NEW.opponent_id,
                                                         'stake_cents', NEW.stake_cents));
            ELSE
                IF OLD.challenger_move IS NULL AND NEW.challenger_move IS NOT NULL THEN
                    INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                    VALUES (gid, coalesce(generation, 0), NEW.challenger_id,
                            'rps_move_submitted', TG_TABLE_NAME, NEW.id::text,
                            jsonb_build_object('choice', NEW.challenger_move));
                END IF;
                IF OLD.opponent_move IS NULL AND NEW.opponent_move IS NOT NULL THEN
                    INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                    VALUES (gid, coalesce(generation, 0), NEW.opponent_id,
                            'rps_move_submitted', TG_TABLE_NAME, NEW.id::text,
                            jsonb_build_object('choice', NEW.opponent_move));
                END IF;
                IF NEW.status IS DISTINCT FROM OLD.status THEN
                    kind := CASE NEW.status
                        WHEN 'betting' THEN 'rps_accepted'
                        WHEN 'active' THEN 'rps_started'
                        WHEN 'resolved' THEN 'rps_resolved'
                        WHEN 'declined' THEN 'rps_declined'
                        WHEN 'cancelled' THEN 'rps_cancelled'
                        WHEN 'expired' THEN 'rps_expired'
                    END;
                    actor := CASE NEW.status
                        WHEN 'betting' THEN NEW.opponent_id
                        WHEN 'declined' THEN NEW.opponent_id
                        WHEN 'cancelled' THEN NEW.challenger_id
                    END;
                    IF kind IS NOT NULL THEN
                        INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                        VALUES (gid, coalesce(generation, 0), actor, kind, TG_TABLE_NAME, NEW.id::text,
                                jsonb_build_object('challenger_id', NEW.challenger_id,
                                                   'opponent_id', NEW.opponent_id,
                                                   'winner_id', NEW.winner_id,
                                                   'stake_cents', NEW.stake_cents));
                    END IF;
                END IF;
            END IF;
            RETURN NULL;
        END IF;

        IF TG_TABLE_NAME = 'rps_bets' THEN
            IF TG_OP = 'DELETE' THEN
                actor := OLD.bettor_id;
                source := OLD.match_id::text || ':' || actor::text;
                kind := 'rps_bet_removed';
                data := jsonb_build_object('side_id', OLD.side_id,
                                           'previous_cents', OLD.amount_cents);
                SELECT group_id INTO gid FROM rps_matches WHERE id = OLD.match_id;
            ELSE
                actor := NEW.bettor_id;
                source := NEW.match_id::text || ':' || actor::text;
                SELECT group_id INTO gid FROM rps_matches WHERE id = NEW.match_id;
                IF TG_OP = 'INSERT' THEN
                    kind := 'rps_bet_created';
                ELSIF NEW.amount_cents IS DISTINCT FROM OLD.amount_cents
                   OR NEW.side_id IS DISTINCT FROM OLD.side_id THEN
                    kind := 'rps_bet_changed';
                END IF;
                data := jsonb_build_object('side_id', NEW.side_id,
                                           'amount_cents', NEW.amount_cents);
            END IF;
            IF gid IS NOT NULL AND kind IS NOT NULL THEN
                SELECT draw_generation INTO generation FROM groups WHERE group_id = gid;
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                VALUES (gid, coalesce(generation, 0), actor, kind, TG_TABLE_NAME, source, data);
            END IF;
            RETURN NULL;
        END IF;

        IF TG_TABLE_NAME = 'chat_messages' THEN
            IF TG_OP = 'INSERT' THEN
                kind := CASE WHEN NEW.kind = 'reaction' THEN 'snowflake_sent' ELSE 'chat_message_sent' END;
            ELSIF NEW.status = 'sent' AND OLD.status IS DISTINCT FROM NEW.status THEN
                kind := 'chat_message_delivered';
            END IF;
            IF kind IS NOT NULL THEN
                INSERT INTO game_events (group_id, draw_generation, actor_id, event_type, source_table, source_id, details)
                VALUES (NEW.group_id, NEW.draw_generation, NEW.sender_id, kind, TG_TABLE_NAME,
                        NEW.id::text, jsonb_build_object('kind', NEW.kind));
            END IF;
            RETURN NULL;
        END IF;

        RETURN NULL;
    END;
    $$ LANGUAGE plpgsql
    """,
]

TRIGGERS = (
    ("participants", "AFTER INSERT OR UPDATE OR DELETE"),
    ("groups", "AFTER UPDATE"),
    ("oracle_bets", "AFTER INSERT OR UPDATE OR DELETE"),
    ("rps_matches", "AFTER INSERT OR UPDATE"),
    ("rps_bets", "AFTER INSERT OR UPDATE OR DELETE"),
    ("chat_messages", "AFTER INSERT OR UPDATE"),
)


def install_activity_schema(cursor):
    """Install additive schema after the legacy migrations have finished."""
    for statement in SCHEMA:
        cursor.execute(statement)
    for table, events in TRIGGERS:
        name = f"game_events_{table}"
        cursor.execute(f"""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = '{name}') THEN
                    CREATE TRIGGER {name} {events} ON {table}
                    FOR EACH ROW EXECUTE FUNCTION capture_game_event();
                END IF;
            END $$
        """)
