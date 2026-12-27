    int key, early, current, ms, rail;
    float first, second;
    int count;
    if (!(std::cin >> count) || count != 1188)
        return 3;
    for (int i = 0; i < count; ++i) {
        if (!(std::cin >> key >> early >> first >> current >> second >> ms >> rail) ||
            key < 21 || key > 108 || ms < 2 || ms > 311 || rail < 0 || rail > 100)
            return 4;
        run(table, raw, key, early, first, current, second, ms, rail);
    }
