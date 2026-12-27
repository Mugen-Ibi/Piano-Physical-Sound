        if constexpr (impact || transport::fullTail) {
            if (bShape != 0) {
                double x = 0., v = 0.;
                auxiliary.move(applied, position, x, v);
                bx = float(auxiliary.x);
                bv = float(auxiliary.v);
                separate = float(x) * bPickup;
            }
        } else if (bPickup != 0) {
            float h = bc * bx + bs * bv;
            float slide = 1 - ((damper - pedalLoss) + slideLoss);
            bv = (bc * bv - bs * bx) * slide;
            bx = h * slide;
            separate = h * bPickup;
        }
