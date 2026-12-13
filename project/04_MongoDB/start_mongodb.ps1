# Starts the project MongoDB server with its data on drive D (C: has too little space).
# Uses port 27018 so it can run alongside the Windows "MongoDB" service (port 27017, data on C:).
# Connect with Compass or mongosh at mongodb://127.0.0.1:27018 , database aviation_q2_2026.
& 'C:\Program Files\MongoDB\Server\9.0\bin\mongod.exe' `
    --dbpath "$PSScriptRoot\data" --port 27018 --bind_ip 127.0.0.1 `
    --logpath "$PSScriptRoot\log\mongod.log" `
    --wiredTigerCollectionBlockCompressor zstd --wiredTigerCacheSizeGB 1.5
