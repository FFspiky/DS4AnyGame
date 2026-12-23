global function DS4AG_TF2_Start

// File-local types. No persistent player data, input commands or game mutations.
struct DS4AG_TF2_Frame
{
    bool valid
    bool titan
    int actor
    int hp
    int maximum
    bool cloaked
    bool melee
    bool wallRunning
    bool hasSoul
    int chassis
    int shield
    int shieldMax
    bool doomed
    string weapon = "-"
    int gun
    bool aim
    bool reloading
    int shots
    int clip
    int cost
}

struct DS4AG_TF2_Edges
{
    int equipment
    int actions
    string kind = "-"
    float actionAt
    int hits
    int loss
    float hitAt
}

void function DS4AG_TF2_Start()
{
    if ( !IsSingleplayer() || IsMultiplayer() )
        return

    array<string> maps = [
        "sp_training", "sp_crashsite", "sp_sewers1", "sp_boomtown_start",
        "sp_boomtown", "sp_boomtown_end", "sp_hub_timeshift", "sp_timeshift_spoke02",
        "sp_beacon", "sp_beacon_spoke0", "sp_tday", "sp_s2s", "sp_skyway_v1"
    ]
    string levelName = GetMapName()
    if ( maps.contains( levelName ) )
        thread DS4AG_TF2_Observe( levelName )
}

DS4AG_TF2_Frame function DS4AG_TF2_Sample()
{
    DS4AG_TF2_Frame f
    array<entity> players = GetPlayerArray()
    if ( players.len() != 1 )
        return f

    entity pilot = players[0]
    if ( !IsValid( pilot ) || !pilot.IsPlayer() || !IsAlive( pilot ) )
        return f
    if ( pilot.GetCinematicEventFlags() != 0 || pilot.ContextAction_IsActive() ||
         pilot.IsWeaponDisabled() )
        return f

    f.hp = pilot.GetHealth()
    f.maximum = pilot.GetMaxHealth()
    if ( f.hp <= 0 || f.maximum < f.hp )
        return f

    f.valid = true
    f.actor = pilot.GetEncodedEHandle()
    f.titan = pilot.IsTitan()
    f.cloaked = pilot.IsCloaked()
    f.melee = pilot.PlayerMelee_IsAttackActive()
    if ( f.titan )
    {
        // Only the locally controlled Titan, never the AI companion or a rodeo target.
        entity soul = pilot.GetTitanSoul()
        if ( IsValid( soul ) && soul.GetTitan() == pilot )
        {
            int shield = soul.GetShieldHealth()
            int shieldMax = soul.GetShieldHealthMax()
            if ( shield >= 0 && shield <= shieldMax )
            {
                f.hasSoul = true
                f.chassis = soul.GetEncodedEHandle()
                f.shield = shield
                f.shieldMax = shieldMax
                f.doomed = soul.IsDoomed()
            }
        }
    }
    else
    {
        f.wallRunning = pilot.IsWallRunning()
    }
    entity gun = pilot.GetActiveWeapon()
    if ( !IsValid( gun ) || gun.GetWeaponOwner() != pilot || gun.IsWeaponOffhand() )
        return f

    string weaponName = gun.GetWeaponClassName()
    if ( weaponName.len() == 0 || weaponName.len() > 40 )
        return f

    f.weapon = weaponName
    f.gun = gun.GetEncodedEHandle()
    f.aim = gun.IsWeaponInAds()
    f.reloading = gun.IsReloading()
    f.shots = gun.GetShotCount()
    f.clip = gun.GetWeaponPrimaryClipCount()
    f.cost = gun.GetAmmoPerShot()
    return f
}

// Compare consecutive game frames before any file-rate limiting.
void function DS4AG_TF2_Compare( DS4AG_TF2_Frame old, DS4AG_TF2_Frame f,
    DS4AG_TF2_Edges edges, float stamp )
{
    bool changed = old.gun != f.gun || old.weapon != f.weapon
    if ( changed )
    {
        edges.equipment++
        edges.actions = 0
        edges.kind = "-"
        edges.actionAt = 0.0
    }

    string kind = "-"
    int count = 1
    if ( f.melee && !old.melee )
        kind = "melee"
    else if ( !changed && !f.melee && f.weapon != "-" )
    {
        int delta = f.shots - old.shots
        if ( f.reloading && !old.reloading )
            kind = "reload"
        else if ( !f.reloading && !old.reloading && !old.melee && old.shots >= 0 && delta > 0 &&
                  f.cost > 0 && f.cost == old.cost && f.clip >= 0 &&
                  old.clip - f.clip == delta * f.cost )
        {
            kind = "fire"
            count = delta
        }
    }
    if ( kind != "-" )
    {
        edges.actions += count
        edges.kind = kind
        edges.actionAt = stamp
    }
    if ( f.hp < old.hp )
    {
        edges.hits++
        edges.loss = old.hp - f.hp
        edges.hitAt = stamp
    }
}

string function DS4AG_TF2_Data( DS4AG_TF2_Frame f, DS4AG_TF2_Edges edges )
{
    if ( !f.valid )
        return "reset"

    string data = f.titan ? "titan" : "pilot"
    data += format( " %i %i %i %i ", f.hp, f.maximum, f.cloaked ? 1 : 0, f.melee ? 1 : 0 )
    data += f.weapon + format( " %i %i %i %i ", edges.equipment, f.aim ? 1 : 0,
        f.reloading ? 1 : 0, edges.actions )
    data += edges.kind + format( " %.3f %i %i %.3f", edges.actionAt, edges.hits,
        edges.loss, edges.hitAt )
    data += format( " %i %i %i %i %i", f.wallRunning ? 1 : 0, f.hasSoul ? 1 : 0,
        f.shield, f.shieldMax, f.doomed ? 1 : 0 )
    return data
}

void function DS4AG_TF2_Observe( string levelName )
{
    DS4AG_TF2_Frame old
    DS4AG_TF2_Edges edges
    int second = GetUnixTimestamp()
    float anchor = PlatformTime()
    int born = second
    float origin = anchor
    float lastStamp = anchor
    float lastTick = Time()
    float lastWrite = -1.0
    int sequence = 0
    int segment = 0
    bool dirty = false
    while ( true )
    {
        WaitFrame()
        if ( !IsSingleplayer() || IsMultiplayer() || GetMapName() != levelName )
            return

        int unixTime = GetUnixTimestamp()
        float stamp = PlatformTime()
        float tick = Time()
        bool restart = stamp < lastStamp || stamp - lastStamp > 0.4 || tick < lastTick ||
            unixTime < second || unixTime - second > 1
        if ( unixTime != second || stamp < lastStamp )
        {
            // Time since the first observed frame of this Unix second is a lower bound.
            second = unixTime
            anchor = stamp
        }
        if ( restart )
        {
            born = second
            origin = stamp
            sequence = 0
            segment = 0
            lastWrite = -1.0
        }
        lastStamp = stamp
        lastTick = tick

        DS4AG_TF2_Frame f = DS4AG_TF2_Sample()
        if ( !f.valid && !old.valid && !dirty )
            continue

        bool baseline = restart || old.valid != f.valid || f.actor != old.actor ||
            old.titan != f.titan || old.maximum != f.maximum ||
            old.hasSoul != f.hasSoul || old.chassis != f.chassis
        if ( baseline )
        {
            segment++
            DS4AG_TF2_Edges clean
            edges = clean
            dirty = true
        }
        else if ( f.valid )
        {
            int actions = edges.actions
            int hits = edges.hits
            int equipment = edges.equipment
            DS4AG_TF2_Compare( old, f, edges, stamp )
            if ( actions != edges.actions || hits != edges.hits || equipment != edges.equipment ||
                 f.aim != old.aim || f.cloaked != old.cloaked || f.reloading != old.reloading ||
                 f.melee != old.melee || f.wallRunning != old.wallRunning ||
                 f.shield != old.shield || f.shieldMax != old.shieldMax || f.doomed != old.doomed )
                dirty = true
        }
        old = f
        // One reset on loss of control. Otherwise 10 Hz, at most 20 Hz while busy.
        float interval = dirty ? 0.05 : 0.10
        if ( stamp - lastWrite < interval )
            continue

        sequence++
        string header = "DS4AG_TF2/3 SP " + levelName
        header += format( " %i %.3f %i %i", born, origin, sequence, segment )
        header += format( " %i %.3f %.3f %.3f ", second, stamp - anchor, stamp, tick )
        string payload = header + DS4AG_TF2_Data( f, edges ) + format( " END %i", sequence )
        if ( payload.len() > 512 )
            return
        try
        {
            if ( sequence % 2 == 0 )
                NSSaveFile( "ds4ag_tf2_0.txt", payload )
            else
                NSSaveFile( "ds4ag_tf2_1.txt", payload )
        }
        catch ( ex )
        {
            // Do not retry a rejected operation every frame.
            return
        }
        lastWrite = stamp
        dirty = false
    }
}
